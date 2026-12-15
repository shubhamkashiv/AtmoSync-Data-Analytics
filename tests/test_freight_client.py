import pytest
import requests
from unittest.mock import Mock

from pipeline.freight_client import FreightAPIError, fetch_freight_data


def test_missing_url(monkeypatch):
    monkeypatch.delenv("FREIGHT_API_URL", raising=False)
    with pytest.raises(FreightAPIError, match="must be configured"):
        fetch_freight_data()


def test_success(monkeypatch):
    monkeypatch.setenv("FREIGHT_API_URL", "https://example.test/freight")
    monkeypatch.setenv("FREIGHT_API_KEY", "test-key")
    session = Mock()
    response = Mock()
    response.json.return_value = {"routes": [{"id": "test-route"}]}
    session.get.return_value = response

    result = fetch_freight_data({"origin": "A"}, session=session)

    assert result["source"] == "Freight provider"
    assert result["raw_response"]["routes"][0]["id"] == "test-route"
    assert session.get.call_args.kwargs["headers"]["Authorization"] == "Bearer test-key"


def test_http_error(monkeypatch):
    monkeypatch.setenv("FREIGHT_API_URL", "https://example.test/freight")
    session = Mock()
    session.get.side_effect = requests.HTTPError("server error")
    with pytest.raises(FreightAPIError, match="request failed"):
        fetch_freight_data(session=session)


def test_invalid_json(monkeypatch):
    monkeypatch.setenv("FREIGHT_API_URL", "https://example.test/freight")
    session = Mock()
    response = Mock()
    response.json.side_effect = ValueError("bad JSON")
    session.get.return_value = response
    with pytest.raises(FreightAPIError, match="invalid JSON"):
        fetch_freight_data(session=session)


def test_invalid_response_type(monkeypatch):
    monkeypatch.setenv("FREIGHT_API_URL", "https://example.test/freight")
    session = Mock()
    response = Mock()
    response.json.return_value = "not an object"
    session.get.return_value = response
    with pytest.raises(FreightAPIError, match="JSON object or list"):
        fetch_freight_data(session=session)


def test_invalid_timeout(monkeypatch):
    monkeypatch.setenv("FREIGHT_API_URL", "https://example.test/freight")
    monkeypatch.setenv("FREIGHT_API_TIMEOUT", "-5")
    with pytest.raises(FreightAPIError, match="must be positive"):
        fetch_freight_data()
