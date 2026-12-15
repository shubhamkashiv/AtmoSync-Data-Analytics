import pytest
import requests
from unittest.mock import Mock

from pipeline.agmarknet_client import AgmarknetError, fetch_market_prices


def test_missing_url(monkeypatch):
    monkeypatch.delenv("AGMARKNET_API_URL", raising=False)
    with pytest.raises(AgmarknetError, match="must be configured"):
        fetch_market_prices()


def test_success(monkeypatch):
    monkeypatch.setenv("AGMARKNET_API_URL", "https://example.test/api")
    monkeypatch.setenv("AGMARKNET_API_KEY", "test-key")
    session = Mock()
    response = Mock()
    response.json.return_value = {"records": [{"commodity": "Test"}]}
    session.get.return_value = response

    result = fetch_market_prices({"state": "Test"}, session=session)

    assert result["source"] == "Agmarknet"
    assert result["raw_response"]["records"][0]["commodity"] == "Test"
    assert session.get.call_args.kwargs["headers"]["Authorization"] == "Bearer test-key"


def test_http_error(monkeypatch):
    monkeypatch.setenv("AGMARKNET_API_URL", "https://example.test/api")
    session = Mock()
    session.get.side_effect = requests.HTTPError("server error")
    with pytest.raises(AgmarknetError, match="request failed"):
        fetch_market_prices(session=session)


def test_invalid_json(monkeypatch):
    monkeypatch.setenv("AGMARKNET_API_URL", "https://example.test/api")
    session = Mock()
    response = Mock()
    response.json.side_effect = ValueError("bad JSON")
    session.get.return_value = response
    with pytest.raises(AgmarknetError, match="invalid JSON"):
        fetch_market_prices(session=session)


def test_invalid_response_type(monkeypatch):
    monkeypatch.setenv("AGMARKNET_API_URL", "https://example.test/api")
    session = Mock()
    response = Mock()
    response.json.return_value = "not an object"
    session.get.return_value = response
    with pytest.raises(AgmarknetError, match="JSON object or list"):
        fetch_market_prices(session=session)


def test_invalid_timeout(monkeypatch):
    monkeypatch.setenv("AGMARKNET_API_URL", "https://example.test/api")
    monkeypatch.setenv("AGMARKNET_TIMEOUT", "-5")
    with pytest.raises(AgmarknetError, match="must be positive"):
        fetch_market_prices()


from pipeline.agmarknet_client import (
    AgmarknetClientError,
    AgmarknetConfigurationError,
    fetch_agmarknet_records,
    convert_agmarknet_records_to_quotes,
)

SAMPLE = {
    "records": [{
        "commodity": "Wheat",
        "market": "Indore",
        "district": "Indore",
        "state": "Madhya Pradesh",
        "arrival_date": "12/12/2026",
        "modal_price": "2500",
    }]
}


def test_missing_api_key_is_rejected(monkeypatch):
    monkeypatch.delenv("AGMARKNET_API_KEY", raising=False)
    with pytest.raises(AgmarknetConfigurationError):
        fetch_agmarknet_records()


def test_invalid_limit_is_rejected(monkeypatch):
    monkeypatch.setenv("AGMARKNET_API_KEY", "test-key")
    with pytest.raises(ValueError):
        fetch_agmarknet_records(limit=0)


def test_invalid_offset_is_rejected(monkeypatch):
    monkeypatch.setenv("AGMARKNET_API_KEY", "test-key")
    with pytest.raises(ValueError):
        fetch_agmarknet_records(offset=-1)


def test_fetch_uses_api_key_and_returns_payload(monkeypatch):
    monkeypatch.setenv("AGMARKNET_API_KEY", "test-key")
    response = Mock()
    response.json.return_value = SAMPLE
    monkeypatch.setattr(
        "pipeline.agmarknet_client.requests.get",
        Mock(return_value=response),
    )
    result = fetch_agmarknet_records(filters={"state": "Madhya Pradesh"})
    assert result == SAMPLE


def test_fetch_http_error_is_wrapped(monkeypatch):
    monkeypatch.setenv("AGMARKNET_API_KEY", "test-key")
    monkeypatch.setattr(
        "pipeline.agmarknet_client.requests.get",
        Mock(side_effect=requests.ConnectionError("offline")),
    )
    with pytest.raises(AgmarknetClientError):
        fetch_agmarknet_records()


def test_fetch_rejects_non_dictionary_payload(monkeypatch):
    monkeypatch.setenv("AGMARKNET_API_KEY", "test-key")
    response = Mock()
    response.json.return_value = []
    monkeypatch.setattr(
        "pipeline.agmarknet_client.requests.get",
        Mock(return_value=response),
    )
    with pytest.raises(AgmarknetClientError):
        fetch_agmarknet_records()


def test_fetch_rejects_non_list_records(monkeypatch):
    monkeypatch.setenv("AGMARKNET_API_KEY", "test-key")
    response = Mock()
    response.json.return_value = {"records": {}}
    monkeypatch.setattr(
        "pipeline.agmarknet_client.requests.get",
        Mock(return_value=response),
    )
    with pytest.raises(AgmarknetClientError):
        fetch_agmarknet_records()


def test_convert_agmarknet_record_to_quote():
    quotes = convert_agmarknet_records_to_quotes(SAMPLE)
    assert len(quotes) == 1
    quote = quotes[0]
    assert quote["product"] == "Wheat"
    assert quote["market"] == "Indore, Madhya Pradesh"
    assert quote["currency"] == "INR"
    assert quote["unit"] == "quintal"
    assert quote["price_per_unit"] == 2500
    assert quote["source"] == "Agmarknet data.gov.in"
    assert quote["is_synthetic"] is False
    assert quote["observed_at"] == "2026-12-12T00:00:00+00:00"


def test_convert_supports_iso_date_and_list_input():
    record = {
        "commodity": "Rice",
        "market": "Bhopal",
        "arrival_date": "2026-12-12",
        "modal_price": 3000,
    }
    quotes = convert_agmarknet_records_to_quotes([record])
    assert len(quotes) == 1
    assert quotes[0]["observed_at"] == "2026-12-12T00:00:00+00:00"


def test_invalid_records_are_skipped():
    records = [
        {"commodity": "Wheat", "market": "Indore",
         "arrival_date": "bad-date", "modal_price": "2500"},
        {"commodity": "Rice", "market": "Bhopal",
         "arrival_date": "12/12/2026", "modal_price": "0"},
        {"commodity": "Maize", "market": "Dewas",
         "arrival_date": "12/12/2026", "modal_price": "not-a-price"},
    ]
    assert convert_agmarknet_records_to_quotes(records) == []

def test_fetch_rejects_reserved_filter_parameters(monkeypatch):
    monkeypatch.setenv("AGMARKNET_API_KEY", "test-key")

    with pytest.raises(ValueError, match="reserved API parameters"):
        fetch_agmarknet_records(filters={"api-key": "override"})


def test_convert_removes_duplicate_market_parts():
    record = {
        "commodity": "Wheat",
        "market": "Indore",
        "district": "Indore",
        "state": "Madhya Pradesh",
        "arrival_date": "12/12/2026",
        "modal_price": "2500",
    }

    quotes = convert_agmarknet_records_to_quotes([record])

    assert quotes[0]["market"] == "Indore, Madhya Pradesh"
