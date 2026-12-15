import json
from datetime import datetime, timezone
from urllib.error import URLError

import pytest

from pipeline.market_data import (
    CsvFreightCostProvider,
    DataGovInAgmarknetProvider,
    MarketProviderConfigurationError,
    MarketProviderError,
    evaluate_with_providers,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


def agmarknet_provider(**overrides):
    settings = {
        "api_key": "test-key-not-a-secret",
        "resource_id": "test-resource",
        "product_mapping": {"Tomato": "tomato"},
        "market_mapping": {"Market A": "A", "Market B": "B"},
        "source_price_unit": "quintal",
        "canonical_unit": "kg",
        "price_to_canonical_unit_factor": 0.01,
        "currency": "INR",
    }
    settings.update(overrides)
    return DataGovInAgmarknetProvider(**settings)


def test_data_gov_provider_maps_and_normalizes_daily_market_prices(monkeypatch):
    requests = []
    monkeypatch.setattr(
        "pipeline.market_data.urlopen",
        lambda request, timeout: (
            requests.append((request, timeout))
            or FakeResponse(
                {
                    "records": [
                        {
                            "commodity": "Tomato",
                            "market": "Market A",
                            "arrival_date": "12/12/2026",
                            "modal_price": "2,500",
                            "unit": "quintal",
                        },
                        {
                            "commodity": "Tomato",
                            "market": "Market B",
                            "arrival_date": "2026-12-12",
                            "modal_price": "3000",
                            "unit": "quintal",
                        },
                        {
                            "commodity": "Unmapped",
                            "market": "Market C",
                            "arrival_date": "2026-12-12",
                            "modal_price": "3000",
                            "unit": "quintal",
                        },
                    ]
                }
            )
        ),
    )

    quotes = agmarknet_provider().fetch_quotes()

    assert len(requests) == 1
    request, timeout = requests[0]
    assert request.full_url.startswith(
        "https://api.data.gov.in/resource/test-resource?"
    )
    assert "api-key=test-key-not-a-secret" in request.full_url
    assert timeout == 15
    assert [quote["product"] for quote in quotes] == ["tomato", "tomato"]
    assert [quote["market"] for quote in quotes] == ["A", "B"]
    assert [quote["price_per_unit"] for quote in quotes] == [25.0, 30.0]
    assert {quote["unit"] for quote in quotes} == {"kg"}
    assert {quote["currency"] for quote in quotes} == {"INR"}
    assert quotes[0]["observed_at"] == "2026-12-12T00:00:00+05:30"
    assert quotes[0]["observed_at_precision"] == "day"
    assert all(not quote["is_synthetic"] for quote in quotes)


def test_provider_requires_credentials_and_explicit_normalization(monkeypatch):
    monkeypatch.delenv("DATA_GOV_IN_API_KEY", raising=False)
    monkeypatch.delenv("AGMARKNET_RESOURCE_ID", raising=False)

    with pytest.raises(MarketProviderConfigurationError, match="DATA_GOV_IN_API_KEY"):
        DataGovInAgmarknetProvider.from_environment(
            product_mapping={"Tomato": "tomato"},
            source_price_unit="quintal",
            canonical_unit="kg",
            price_to_canonical_unit_factor=0.01,
            currency="INR",
        )

    with pytest.raises(MarketProviderConfigurationError, match="product_mapping"):
        DataGovInAgmarknetProvider(
            api_key="test-key",
            resource_id="resource",
            product_mapping={},
            source_price_unit="quintal",
            canonical_unit="kg",
            price_to_canonical_unit_factor=0.01,
            currency="INR",
        )


def test_provider_rejects_source_unit_mismatch(monkeypatch):
    monkeypatch.setattr(
        "pipeline.market_data.urlopen",
        lambda *_args, **_kwargs: FakeResponse(
            {
                "records": [
                    {
                        "commodity": "Tomato",
                        "market": "Market A",
                        "arrival_date": "2026-12-12",
                        "modal_price": "2500",
                        "unit": "tonne",
                    }
                ]
            }
        ),
    )

    with pytest.raises(MarketProviderError, match="source unit"):
        agmarknet_provider().fetch_quotes()


def test_provider_network_error_does_not_expose_api_key(monkeypatch):
    provider = agmarknet_provider()
    monkeypatch.setattr(
        "pipeline.market_data.urlopen",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            URLError("failed request containing test-key-not-a-secret")
        ),
    )

    with pytest.raises(MarketProviderError) as error:
        provider.fetch_quotes()

    assert "test-key-not-a-secret" not in str(error.value)


def test_csv_freight_provider_and_shared_ranker(tmp_path, monkeypatch):
    route_path = tmp_path / "freight.csv"
    route_path.write_text(
        "origin,destination,currency,unit,transport_cost_per_unit,source,is_synthetic\n"
        "A,B,INR,kg,2.0,carrier-quote-1,false\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "pipeline.market_data.urlopen",
        lambda *_args, **_kwargs: FakeResponse(
            {
                "records": [
                    {
                        "commodity": "Tomato",
                        "market": "Market A",
                        "arrival_date": "12/12/2026",
                        "modal_price": "2500",
                        "unit": "quintal",
                    },
                    {
                        "commodity": "Tomato",
                        "market": "Market B",
                        "arrival_date": "12/12/2026",
                        "modal_price": "3000",
                        "unit": "quintal",
                    },
                ]
            }
        ),
    )
    prices = agmarknet_provider()
    freight = CsvFreightCostProvider(route_path)

    opportunities = evaluate_with_providers(
        prices,
        freight,
        now=datetime(2026, 12, 12, 12, tzinfo=timezone.utc),
    )

    assert len(opportunities) == 1
    assert opportunities[0]["origin"] == "A"
    assert opportunities[0]["destination"] == "B"
    assert opportunities[0]["estimated_net_margin_per_unit"] == pytest.approx(3)
    assert opportunities[0]["rank"] == 1
    assert opportunities[0]["data_classification"] == (
        "EXTERNAL INPUT — SOURCE NOT VERIFIED"
    )


def test_csv_freight_provider_rejects_invalid_synthetic_flag(tmp_path):
    route_path = tmp_path / "freight.csv"
    route_path.write_text(
        "origin,destination,currency,unit,transport_cost_per_unit,source,is_synthetic\n"
        "A,B,INR,kg,2.0,carrier quote,maybe\n",
        encoding="utf-8",
    )

    with pytest.raises(MarketProviderError, match="is_synthetic"):
        CsvFreightCostProvider(route_path).fetch_route_costs()
