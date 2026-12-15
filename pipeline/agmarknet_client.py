"""Backward-compatible Agmarknet client and market quote adapter."""

import csv
import math
import os
from datetime import datetime, timezone

import requests


DEFAULT_API_URL = (
    "https://api.data.gov.in/resource/"
    "35985678-0d79-46b4-9ed6-6f13308a1d24"
)


class AgmarknetError(Exception):
    """Backward-compatible Agmarknet error."""


class AgmarknetConfigurationError(AgmarknetError):
    """Raised when API configuration is missing."""


class AgmarknetClientError(AgmarknetError):
    """Raised when API requests or responses fail."""


def fetch_market_prices(params=None, session=None):
    """Legacy Agmarknet transport interface."""
    url = os.environ.get("AGMARKNET_API_URL", "").strip()
    if not url:
        raise AgmarknetError("AGMARKNET_API_URL must be configured.")

    try:
        timeout = float(os.environ.get("AGMARKNET_TIMEOUT", "30"))
    except ValueError as error:
        raise AgmarknetError("AGMARKNET_TIMEOUT must be numeric.") from error

    if timeout <= 0:
        raise AgmarknetError("AGMARKNET_TIMEOUT must be positive.")

    client = session if session is not None else requests
    headers = {}
    api_key = os.environ.get("AGMARKNET_API_KEY", "").strip()
    if api_key:
        headers["Authorization"] = "Bearer " + api_key

    try:
        response = client.get(
            url, params=dict(params or {}), headers=headers, timeout=timeout
        )
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as error:
        raise AgmarknetError("Agmarknet API request failed.") from error
    except ValueError as error:
        raise AgmarknetError("Agmarknet API returned invalid JSON.") from error

    if not isinstance(payload, (dict, list)):
        raise AgmarknetError(
            "Agmarknet response must be a JSON object or list."
        )

    return {"source": "Agmarknet", "raw_response": payload}


def fetch_agmarknet_records(filters=None, limit=100, offset=0, timeout=None):
    """Fetch records from the data.gov.in Agmarknet resource."""
    api_key = os.environ.get("AGMARKNET_API_KEY", "").strip()
    if not api_key:
        raise AgmarknetConfigurationError(
            "AGMARKNET_API_KEY is not configured."
        )

    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer.")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("offset must be a non-negative integer.")

    params = {
        "api-key": api_key,
        "format": "json",
        "limit": limit,
        "offset": offset,
    }
    if filters is not None:
        if not isinstance(filters, dict):
            raise ValueError("filters must be a dictionary.")

        reserved_params = {"api-key", "format", "limit", "offset"}
        if reserved_params.intersection(filters):
            raise ValueError("filters cannot override reserved API parameters.")

        params.update(filters)

    url = os.environ.get("AGMARKNET_API_URL", DEFAULT_API_URL)
    request_timeout = (
        float(timeout) if timeout is not None
        else float(os.environ.get("AGMARKNET_TIMEOUT", "20"))
    )
    if request_timeout <= 0:
        raise ValueError("timeout must be positive.")

    try:
        response = requests.get(url, params=params, timeout=request_timeout)
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as error:
        raise AgmarknetClientError(
            "Agmarknet request failed: {}".format(type(error).__name__)
        ) from error

    if not isinstance(payload, dict):
        raise AgmarknetClientError("Unexpected Agmarknet response format.")

    if not isinstance(payload.get("records", []), list):
        raise AgmarknetClientError("Agmarknet records must be a list.")

    return payload


def convert_agmarknet_records_to_quotes(raw_response):
    """Convert Agmarknet records to the arbitrage quote contract."""
    if isinstance(raw_response, list):
        records = raw_response
    elif isinstance(raw_response, dict):
        records = raw_response.get("records", [])
    else:
        raise ValueError("Agmarknet response must be a dictionary or list.")

    if not isinstance(records, list):
        raise ValueError("Agmarknet records must be a list.")

    quotes = []

    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError(
                "Agmarknet record {} must be a dictionary.".format(index)
            )

        required = ("commodity", "market", "arrival_date", "modal_price")
        if any(
            record.get(field) is None
            or str(record.get(field)).strip() == ""
            for field in required
        ):
            continue

        try:
            price = float(record["modal_price"])
        except (TypeError, ValueError):
            continue

        if not math.isfinite(price) or price <= 0:
            continue

        observed_at = None
        for date_format in ("%d/%m/%Y", "%Y-%m-%d"):
            try:
                observed_at = datetime.strptime(
                    str(record["arrival_date"]).strip(), date_format
                ).replace(tzinfo=timezone.utc)
                break
            except ValueError:
                continue

        if observed_at is None:
            continue

        market_parts = []
        for field in ("market", "district", "state"):
            value = record.get(field)
            if value:
                value = str(value).strip()
                if value and value.casefold() not in {
                    part.casefold() for part in market_parts
                }:
                    market_parts.append(value)

        quotes.append({
            "product": str(record["commodity"]).strip(),
            "market": ", ".join(market_parts),
            "currency": "INR",
            "unit": "quintal",
            "price_per_unit": price,
            "observed_at": observed_at.isoformat(),
            "source": "Agmarknet data.gov.in",
            "is_synthetic": False,
        })

    return quotes


def load_agmarknet_csv_as_quotes(csv_path):
    """Load downloaded Agmarknet CSV and normalize it to market quotes."""
    required_columns = {
        "Arrival_Date", "Commodity", "District",
        "Market", "Modal_Price", "State"
    }

    try:
        with open(csv_path, "r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            missing = required_columns.difference(reader.fieldnames or [])
            if missing:
                raise AgmarknetClientError(
                    "Agmarknet CSV missing columns: " + ", ".join(sorted(missing))
                )

            records = []
            for row in reader:
                records.append({
                    "arrival_date": row["Arrival_Date"],
                    "commodity": row["Commodity"],
                    "district": row["District"],
                    "market": row["Market"],
                    "modal_price": row["Modal_Price"],
                    "state": row["State"],
                })

    except OSError as error:
        raise AgmarknetClientError(
            "Unable to read the Agmarknet CSV file."
        ) from error

    return convert_agmarknet_records_to_quotes(records)
