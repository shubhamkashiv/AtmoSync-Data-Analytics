"""Generic freight-provider HTTP transport."""

import os
import requests


class FreightAPIError(Exception):
    """Freight configuration or request error."""


def fetch_freight_data(params=None, session=None):
    url = os.environ.get("FREIGHT_API_URL", "").strip()
    if not url:
        raise FreightAPIError("FREIGHT_API_URL must be configured.")

    try:
        timeout = float(os.environ.get("FREIGHT_API_TIMEOUT", "30"))
    except ValueError as error:
        raise FreightAPIError("FREIGHT_API_TIMEOUT must be numeric.") from error

    if timeout <= 0:
        raise FreightAPIError("FREIGHT_API_TIMEOUT must be positive.")

    client = session if session is not None else requests
    headers = {}
    api_key = os.environ.get("FREIGHT_API_KEY", "").strip()
    if api_key:
        headers["Authorization"] = "Bearer " + api_key

    try:
        response = client.get(
            url, params=dict(params or {}), headers=headers, timeout=timeout
        )
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as error:
        raise FreightAPIError("Freight API request failed.") from error
    except ValueError as error:
        raise FreightAPIError("Freight API returned invalid JSON.") from error

    if not isinstance(payload, (dict, list)):
        raise FreightAPIError("Freight response must be a JSON object or list.")

    return {"source": "Freight provider", "raw_response": payload}
