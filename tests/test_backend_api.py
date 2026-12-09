"""Tests for container registration and dead-letter replay endpoints."""

import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from backend import app as backend_app
from iot_simulator.container_metadata import DEMO_CONTAINER_METADATA


EVENT = {
    "event_id": "123e4567-e89b-42d3-a456-426614174000",
    "container_id": "CONTAINER-001",
    "product": "DEMO-PRODUCT-001",
    "temperature": 4.82,
    "humidity": 72.16,
    "vibration": 0.21,
    "timestamp": "2026-11-23T21:32:27.431+00:00",
    "source": "simulation",
}


def _connection_with_rows(*rows):
    connection = MagicMock()
    connection.__enter__.return_value = connection
    remaining = list(rows)

    def execute(*_args, **_kwargs):
        cursor = MagicMock()
        cursor.fetchone.return_value = remaining.pop(0) if remaining else None
        return cursor

    connection.execute.side_effect = execute
    return connection


def test_container_registration_persists_demo_metadata():
    metadata = DEMO_CONTAINER_METADATA["CONTAINER-001"]
    connection = _connection_with_rows()

    with patch("backend.app.connect_database", return_value=connection):
        response = backend_app.register_container(
            backend_app.ContainerRegistration(**metadata)
        )

    assert response["container_id"] == metadata["container_id"]
    assert response["product"] == metadata["product"]
    sql, values = connection.execute.call_args.args
    assert sql.startswith("INSERT INTO containers")
    assert values == tuple(metadata.values())


def test_health_check_reports_postgres_failure_as_unhealthy():
    import psycopg

    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.execute.side_effect = psycopg.OperationalError("unavailable")
    response = MagicMock()

    with patch("backend.app.connect_database", return_value=connection):
        body = backend_app.health(response)

    assert response.status_code == 503
    assert body["status"] == "degraded"
    assert body["postgres"] == "unavailable"


def test_duplicate_registration_returns_conflict_without_overwriting():
    import psycopg

    metadata = DEMO_CONTAINER_METADATA["CONTAINER-001"]
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.execute.side_effect = psycopg.errors.UniqueViolation(
        "duplicate key"
    )

    with (
        patch("backend.app.connect_database", return_value=connection),
        pytest.raises(HTTPException) as error,
    ):
        backend_app.register_container(
            backend_app.ContainerRegistration(**metadata)
        )

    assert error.value.status_code == 409
    assert error.value.detail == "Container already exists."


def test_replay_endpoint_queues_validated_payload_in_outbox():
    connection = _connection_with_rows(
        {
            "dead_letter_id": 7,
            "raw_payload": json.dumps(EVENT),
            "status": "open",
        }
    )

    with patch("backend.app.connect_database", return_value=connection):
        response = backend_app.replay_dead_letter(
            7,
            backend_app.ReplayRequest(),
        )

    assert response == {
        "status": "replay_queued",
        "event_id": EVENT["event_id"],
    }
    calls = connection.execute.call_args_list
    assert "FOR UPDATE" in calls[0].args[0]
    assert "kafka:sensor.raw" in calls[1].args[0]
    assert "DO UPDATE" in calls[1].args[0]
    assert calls[1].args[1][0] == EVENT["event_id"]
    assert "replay_event_id = %s" in calls[2].args[0]


def test_replay_endpoint_rejects_invalid_corrected_event():
    connection = _connection_with_rows(
        {"dead_letter_id": 8, "raw_payload": "not-json", "status": "open"}
    )

    with (
        patch("backend.app.connect_database", return_value=connection),
        pytest.raises(HTTPException) as error,
    ):
        backend_app.replay_dead_letter(
            8,
            backend_app.ReplayRequest(event={"event_id": "not-a-uuid"}),
        )

    assert error.value.status_code == 422
    assert connection.execute.call_count == 1


def test_dead_letter_resolution_requires_and_records_operator_note():
    connection = _connection_with_rows({"status": "open"})

    with patch("backend.app.connect_database", return_value=connection):
        response = backend_app.resolve_dead_letter(
            9,
            backend_app.ResolutionRequest(note="Reviewed and reconciled."),
        )

    assert response == {"status": "resolved", "dead_letter_id": 9}
    update_sql, update_values = connection.execute.call_args.args
    assert "resolution_note = %s" in update_sql
    assert update_values == ("Reviewed and reconciled.", 9)
