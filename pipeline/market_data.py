"""Provider interfaces for externally sourced market and freight inputs."""

import csv
import json
import math
import os
from datetime import datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Protocol
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pipeline.arbitrage import evaluate_arbitrage_opportunities


class MarketProviderConfigurationError(ValueError):
    """Raised when a market-data provider lacks explicit configuration."""


class MarketProviderError(RuntimeError):
    """Raised when an external market or freight source is unusable."""


class MarketPriceProvider(Protocol):
    """Interface implemented by market quote sources."""

    def fetch_quotes(self) -> list[dict]:
        """Return normalized, attributed per-unit market quotes."""


class FreightCostProvider(Protocol):
    """Interface implemented by route-cost sources."""

    def fetch_route_costs(self) -> list[dict]:
        """Return attributed route costs in the quote currency and unit."""


DEFAULT_AGMARKNET_FIELDS = {
    "commodity": "commodity",
    "market": "market",
    "observed_at": "arrival_date",
    "price": "modal_price",
    "price_unit": "unit",
}


def _required_text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise MarketProviderConfigurationError(
            "{} must be a non-empty string.".format(name)
        )
    return value.strip()


def _normalization_map(mapping, name):
    if not isinstance(mapping, dict) or not mapping:
        raise MarketProviderConfigurationError(
            "{} must be a non-empty mapping.".format(name)
        )
    normalized = {}
    for source, target in mapping.items():
        source = _required_text(source, name + " source")
        target = _required_text(target, name + " target")
        normalized[source.casefold()] = target
    return normalized


class DataGovInAgmarknetProvider:
    """Fetch Agmarknet API rows using explicit product and price-unit rules.

    Date-only source observations are interpreted at midnight in
    ``source_timezone``. The original source precision is returned with each
    quote; no intraday observation time is inferred.
    """

    endpoint = "https://api.data.gov.in/resource/{}"

    def __init__(
        self,
        *,
        api_key,
        resource_id,
        product_mapping,
        source_price_unit,
        canonical_unit,
        price_to_canonical_unit_factor,
        currency,
        market_mapping=None,
        fields=None,
        source_timezone="Asia/Kolkata",
        timeout=15,
        row_limit=1000,
    ):
        self._api_key = _required_text(api_key, "api_key")
        self.resource_id = _required_text(resource_id, "resource_id")
        self.product_mapping = _normalization_map(
            product_mapping, "product_mapping"
        )
        self.market_mapping = _normalization_map(
            market_mapping or {}, "market_mapping"
        ) if market_mapping else {}
        self.source_price_unit = _required_text(
            source_price_unit, "source_price_unit"
        )
        self.canonical_unit = _required_text(canonical_unit, "canonical_unit")
        self.currency = _required_text(currency, "currency")

        try:
            factor = float(price_to_canonical_unit_factor)
        except (TypeError, ValueError, OverflowError) as error:
            raise MarketProviderConfigurationError(
                "price_to_canonical_unit_factor must be finite and positive."
            ) from error
        if not math.isfinite(factor) or factor <= 0:
            raise MarketProviderConfigurationError(
                "price_to_canonical_unit_factor must be finite and positive."
            )
        self.price_to_canonical_unit_factor = factor

        self.source_timezone = _required_text(
            source_timezone, "source_timezone"
        )
        try:
            self._source_zone = ZoneInfo(self.source_timezone)
        except ZoneInfoNotFoundError as error:
            raise MarketProviderConfigurationError(
                "source_timezone must be a recognized IANA timezone."
            ) from error

        self.fields = dict(DEFAULT_AGMARKNET_FIELDS)
        if fields is not None:
            if not isinstance(fields, dict):
                raise MarketProviderConfigurationError(
                    "fields must be a mapping."
                )
            for name in self.fields:
                if name in fields:
                    self.fields[name] = _required_text(
                        fields[name], "fields." + name
                    )

        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
            raise MarketProviderConfigurationError(
                "timeout must be positive."
            )
        if not math.isfinite(timeout) or timeout <= 0:
            raise MarketProviderConfigurationError("timeout must be positive.")
        if isinstance(row_limit, bool) or not isinstance(row_limit, int):
            raise MarketProviderConfigurationError(
                "row_limit must be an integer from 1 to 10000."
            )
        if not 1 <= row_limit <= 10000:
            raise MarketProviderConfigurationError(
                "row_limit must be an integer from 1 to 10000."
            )
        self.timeout = timeout
        self.row_limit = row_limit

    @classmethod
    def from_environment(cls, **normalization):
        """Build the optional provider without printing credential values."""
        api_key = os.environ.get("DATA_GOV_IN_API_KEY", "").strip()
        resource_id = os.environ.get("AGMARKNET_RESOURCE_ID", "").strip()
        if not api_key or not resource_id:
            raise MarketProviderConfigurationError(
                "Configure DATA_GOV_IN_API_KEY and AGMARKNET_RESOURCE_ID "
                "before enabling Agmarknet."
            )
        return cls(
            api_key=api_key,
            resource_id=resource_id,
            **normalization
        )

    def _parse_observation_time(self, value, row_number):
        if not isinstance(value, str) or not value.strip():
            raise MarketProviderError(
                "Agmarknet record {} has no observation date.".format(
                    row_number
                )
            )
        value = value.strip()
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            parsed = None
            for date_format in ("%d/%m/%Y", "%d-%m-%Y"):
                try:
                    parsed_date = datetime.strptime(value, date_format).date()
                    parsed = datetime.combine(parsed_date, time.min)
                    break
                except ValueError:
                    continue
        if parsed is None:
            raise MarketProviderError(
                "Agmarknet record {} has an unsupported observation date."
                .format(row_number)
            )
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            parsed = parsed.replace(tzinfo=self._source_zone)
        return parsed, ("timestamp" if "T" in value else "day")

    def _read_records(self):
        query = urlencode(
            {
                "api-key": self._api_key,
                "format": "json",
                "limit": self.row_limit,
            }
        )
        url = self.endpoint.format(self.resource_id) + "?" + query
        request = Request(url, headers={"Accept": "application/json"})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (URLError, OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise MarketProviderError(
                "Unable to retrieve valid JSON from data.gov.in."
            ) from None
        if not isinstance(payload, dict) or not isinstance(
            payload.get("records"), list
        ):
            raise MarketProviderError(
                "The data.gov.in response does not contain a records list."
            )
        return payload["records"]

    def fetch_quotes(self):
        """Return only records covered by explicit commodity mappings."""
        quotes = []
        for row_number, record in enumerate(self._read_records(), start=1):
            if not isinstance(record, dict):
                raise MarketProviderError(
                    "Agmarknet record {} must be an object.".format(row_number)
                )

            source_product = record.get(self.fields["commodity"])
            if not isinstance(source_product, str):
                continue
            product = self.product_mapping.get(source_product.strip().casefold())
            if product is None:
                continue

            source_market = record.get(self.fields["market"])
            if not isinstance(source_market, str) or not source_market.strip():
                raise MarketProviderError(
                    "Agmarknet record {} has no market.".format(row_number)
                )
            source_market = source_market.strip()
            market = self.market_mapping.get(
                source_market.casefold(), source_market
            )

            unit_field = self.fields.get("price_unit")
            observed_unit = record.get(unit_field) if unit_field else None
            if observed_unit not in (None, "") and str(
                observed_unit
            ).strip().casefold() != self.source_price_unit.casefold():
                raise MarketProviderError(
                    "Agmarknet record {} price unit does not match the "
                    "configured source unit.".format(row_number)
                )

            try:
                source_price = Decimal(
                    str(record[self.fields["price"]]).replace(",", "").strip()
                )
            except (KeyError, InvalidOperation, AttributeError):
                raise MarketProviderError(
                    "Agmarknet record {} has an invalid modal price.".format(
                        row_number
                    )
                ) from None
            if not source_price.is_finite() or source_price <= 0:
                raise MarketProviderError(
                    "Agmarknet record {} modal price must be finite and "
                    "positive.".format(row_number)
                )

            observed_at, precision = self._parse_observation_time(
                record.get(self.fields["observed_at"]), row_number
            )
            normalized_price = float(
                source_price * Decimal(str(self.price_to_canonical_unit_factor))
            )
            quotes.append(
                {
                    "product": product,
                    "market": market,
                    "currency": self.currency,
                    "unit": self.canonical_unit,
                    "price_per_unit": normalized_price,
                    "observed_at": observed_at.isoformat(),
                    "observed_at_precision": precision,
                    "source": (
                        "data.gov.in Agmarknet resource {}; source "
                        "not independently verified".format(self.resource_id)
                    ),
                    "is_synthetic": False,
                }
            )
        return quotes


class CsvFreightCostProvider:
    """Load explicitly attributed, unit-normalized route costs from CSV."""

    required_fields = (
        "origin",
        "destination",
        "currency",
        "unit",
        "transport_cost_per_unit",
        "source",
        "is_synthetic",
    )

    def __init__(self, path):
        self.path = Path(path)

    def fetch_route_costs(self):
        """Read route costs while preserving their source classification."""
        try:
            file_handle = self.path.open(
                mode="r", encoding="utf-8-sig", newline=""
            )
        except OSError:
            raise MarketProviderError(
                "The configured freight-cost CSV is unavailable."
            ) from None

        with file_handle:
            reader = csv.DictReader(file_handle)
            missing = set(self.required_fields).difference(
                reader.fieldnames or ()
            )
            if missing:
                raise MarketProviderError(
                    "Freight-cost CSV is missing required columns: "
                    + ", ".join(sorted(missing))
                    + "."
                )

            routes = []
            for row_number, row in enumerate(reader, start=2):
                try:
                    cost = Decimal(
                        row["transport_cost_per_unit"].strip()
                    )
                except (InvalidOperation, AttributeError):
                    raise MarketProviderError(
                        "Freight-cost row {} has an invalid per-unit cost."
                        .format(row_number)
                    ) from None
                if not cost.is_finite() or cost < 0:
                    raise MarketProviderError(
                        "Freight-cost row {} cost must be finite and "
                        "non-negative.".format(row_number)
                    )
                synthetic_value = row["is_synthetic"].strip().casefold()
                if synthetic_value not in ("true", "false"):
                    raise MarketProviderError(
                        "Freight-cost row {} is_synthetic must be true or "
                        "false.".format(row_number)
                    )
                route = {
                    field: row[field].strip()
                    for field in (
                        "origin",
                        "destination",
                        "currency",
                        "unit",
                        "source",
                    )
                }
                if any(not value for value in route.values()):
                    raise MarketProviderError(
                        "Freight-cost row {} contains an empty required value."
                        .format(row_number)
                    )
                route["transport_cost_per_unit"] = float(cost)
                route["is_synthetic"] = synthetic_value == "true"
                routes.append(route)
        return routes


def evaluate_with_providers(
    price_provider,
    freight_provider,
    **evaluation_options
):
    """Evaluate provider-supplied records using the shared validated ranker."""
    fetch_quotes = getattr(price_provider, "fetch_quotes", None)
    fetch_route_costs = getattr(freight_provider, "fetch_route_costs", None)
    if not callable(fetch_quotes) or not callable(fetch_route_costs):
        raise MarketProviderConfigurationError(
            "Providers must implement fetch_quotes and fetch_route_costs."
        )
    quotes = fetch_quotes()
    routes = fetch_route_costs()
    if not isinstance(quotes, (list, tuple)) or not isinstance(
        routes, (list, tuple)
    ):
        raise MarketProviderError(
            "Providers must return lists or tuples of attributed records."
        )
    return evaluate_arbitrage_opportunities(
        quotes,
        routes,
        **evaluation_options
    )
