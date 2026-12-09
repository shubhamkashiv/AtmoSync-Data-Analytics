"""Tests for the mocked AtmoSync container-registration client."""

import json
from io import BytesIO
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import pytest

from iot_simulator.container_metadata import DEMO_CONTAINER_METADATA
from iot_simulator.container_registration import (
    API_BASE_URL_ENV,
    API_KEY_ENV,
    ContainerRegistrationError,
    main,
    register_container,
    register_demo_containers,
)


def make_response(metadata):
    response = MagicMock()
    response.status = 201
    response.read.return_value = json.dumps(
        {
            "container_id": metadata["container_id"],
            "product": metadata["product"],
            "status": "in_transit",
            "created_at": "2026-12-08T12:00:00Z",
        }
    ).encode("utf-8")
    response.__enter__.return_value = response
    return response


def test_register_demo_containers_posts_each_payload_with_bearer_auth():
    responses = [
        make_response(metadata)
        for metadata in DEMO_CONTAINER_METADATA.values()
    ]

    with patch(
        "iot_simulator.container_registration.urlopen",
        side_effect=responses,
    ) as urlopen_mock:
        results = register_demo_containers(
            "https://atmosync.example.test/",
            "test-api-key",
        )

    assert len(results) == 3
    assert all(result.succeeded for result in results)
    assert [result.container_id for result in results] == list(
        DEMO_CONTAINER_METADATA
    )
    assert urlopen_mock.call_count == 3

    for call, metadata in zip(urlopen_mock.call_args_list, DEMO_CONTAINER_METADATA.values()):
        request = call.args[0]
        assert request.full_url == (
            "https://atmosync.example.test/api/v1/containers"
        )
        assert request.get_method() == "POST"
        assert request.get_header("Authorization") == "Bearer test-api-key"
        assert request.get_header("Content-type") == "application/json"
        assert json.loads(request.data.decode("utf-8")) == metadata
        assert call.kwargs["timeout"] > 0


def test_duplicate_registration_with_unverified_metadata_is_a_failure():
    metadata = next(iter(DEMO_CONTAINER_METADATA.values()))
    secret = "sensitive-test-token"
    error_body = json.dumps(
        {"detail": "Container already exists.", "debug": secret}
    ).encode("utf-8")
    http_error = HTTPError(
        "https://atmosync.example.test/api/v1/containers",
        409,
        "Conflict",
        None,
        BytesIO(error_body),
    )
    lookup_response = MagicMock()
    lookup_response.status = 200
    lookup_response.read.return_value = json.dumps(
        {"container_id": metadata["container_id"], "product": "OTHER-PRODUCT"}
    ).encode("utf-8")
    lookup_response.__enter__.return_value = lookup_response

    with patch(
        "iot_simulator.container_registration.urlopen",
        side_effect=[http_error, lookup_response],
    ):
        with pytest.raises(ContainerRegistrationError) as error:
            register_container(
                metadata,
                "https://atmosync.example.test",
                secret,
            )

    assert "metadata does not match" in str(error.value)
    assert secret not in str(error.value)


def test_duplicate_registration_is_success_only_when_all_fields_match():
    metadata = next(iter(DEMO_CONTAINER_METADATA.values()))
    http_error = HTTPError(
        "https://atmosync.example.test/api/v1/containers",
        409,
        "Conflict",
        None,
        BytesIO(b'{"detail":"Container already exists."}'),
    )
    lookup_response = MagicMock()
    lookup_response.status = 200
    lookup_response.read.return_value = json.dumps(metadata).encode("utf-8")
    lookup_response.__enter__.return_value = lookup_response

    with patch(
        "iot_simulator.container_registration.urlopen",
        side_effect=[http_error, lookup_response],
    ) as urlopen_mock:
        register_container(
            metadata,
            "https://atmosync.example.test",
            "test-api-key",
        )

    assert urlopen_mock.call_count == 2
    lookup_request = urlopen_mock.call_args_list[1].args[0]
    assert lookup_request.get_method() == "GET"
    assert lookup_request.full_url.endswith(
        "/api/v1/containers/{}/registration".format(metadata["container_id"])
    )


def test_other_http_errors_are_reported_without_response_details():
    metadata = next(iter(DEMO_CONTAINER_METADATA.values()))
    secret = "sensitive-test-token"
    http_error = HTTPError(
        "https://atmosync.example.test/api/v1/containers",
        401,
        "Unauthorized",
        None,
        BytesIO(secret.encode("utf-8")),
    )

    with patch(
        "iot_simulator.container_registration.urlopen",
        side_effect=http_error,
    ):
        with pytest.raises(ContainerRegistrationError) as error:
            register_container(
                metadata,
                "https://atmosync.example.test",
                secret,
            )

    assert "HTTP 401" in str(error.value)
    assert secret not in str(error.value)


def test_registration_rejects_missing_required_fields_before_http_call():
    metadata = dict(next(iter(DEMO_CONTAINER_METADATA.values())))
    del metadata["product"]

    with patch("iot_simulator.container_registration.urlopen") as urlopen_mock:
        with pytest.raises(ContainerRegistrationError, match="product"):
            register_container(
                metadata,
                "https://atmosync.example.test",
                "test-api-key",
            )

    urlopen_mock.assert_not_called()


def test_main_requires_environment_configuration_without_calling_api(
    monkeypatch,
    capsys,
):
    monkeypatch.delenv(API_BASE_URL_ENV, raising=False)
    monkeypatch.delenv(API_KEY_ENV, raising=False)

    with patch("iot_simulator.container_registration.urlopen") as urlopen_mock:
        result = main()

    output = capsys.readouterr()
    assert result == 1
    assert API_BASE_URL_ENV in output.err
    assert API_KEY_ENV not in output.out + output.err
    urlopen_mock.assert_not_called()


def test_main_requires_api_key_without_calling_api(monkeypatch, capsys):
    monkeypatch.setenv(API_BASE_URL_ENV, "http://localhost:8001")
    monkeypatch.delenv(API_KEY_ENV, raising=False)

    with patch("iot_simulator.container_registration.urlopen") as urlopen_mock:
        result = main()

    output = capsys.readouterr()
    assert result == 1
    assert API_KEY_ENV in output.err
    urlopen_mock.assert_not_called()


def test_main_prints_per_container_success_without_printing_api_key(
    monkeypatch,
    capsys,
):
    secret = "sensitive-test-token"
    monkeypatch.setenv(API_BASE_URL_ENV, "http://localhost:8001")
    monkeypatch.setenv(API_KEY_ENV, secret)
    responses = [
        make_response(metadata)
        for metadata in DEMO_CONTAINER_METADATA.values()
    ]

    with patch(
        "iot_simulator.container_registration.urlopen",
        side_effect=responses,
    ):
        result = main()

    output = capsys.readouterr()
    assert result == 0
    for container_id in DEMO_CONTAINER_METADATA:
        assert "Registered {} successfully.".format(container_id) in output.out
    assert secret not in output.out + output.err


def test_main_reports_duplicate_and_continues_registering_other_containers(
    monkeypatch,
    capsys,
):
    secret = "sensitive-test-token"
    monkeypatch.setenv(API_BASE_URL_ENV, "http://localhost:8001")
    monkeypatch.setenv(API_KEY_ENV, secret)
    duplicate = HTTPError(
        "http://localhost:8001/api/v1/containers",
        409,
        "Conflict",
        None,
        BytesIO(b'{"detail":"Container already exists."}'),
    )
    matching_lookup = MagicMock()
    matching_lookup.status = 200
    matching_lookup.read.return_value = json.dumps(
        next(iter(DEMO_CONTAINER_METADATA.values()))
    ).encode("utf-8")
    matching_lookup.__enter__.return_value = matching_lookup
    remaining_responses = [
        make_response(metadata)
        for metadata in list(DEMO_CONTAINER_METADATA.values())[1:]
    ]

    with patch(
        "iot_simulator.container_registration.urlopen",
        side_effect=[duplicate, matching_lookup] + remaining_responses,
    ) as urlopen_mock:
        result = main()

    output = capsys.readouterr()
    assert result == 0
    assert "Registered CONTAINER-001 successfully." in output.out
    assert "Registered CONTAINER-002 successfully." in output.out
    assert "Registered CONTAINER-003 successfully." in output.out
    assert secret not in output.out + output.err
    assert urlopen_mock.call_count == 4
