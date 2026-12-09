"""Small operational API for container registration and DLQ reconciliation."""

import json
import os
import secrets
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field

from backend.db import connect_database
from pipeline.data_validator import validate_sensor_event


app = FastAPI(title="AtmoSync Operational API", version="1.0.0")


class ContainerRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    container_id: str = Field(min_length=1, max_length=80)
    product: str = Field(min_length=1, max_length=120)
    quantity_kg: float = Field(gt=0, le=10_000_000)
    origin: str = Field(min_length=1, max_length=160)
    destination: str = Field(min_length=1, max_length=160)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    min_temp_c: float = Field(ge=-80, le=100)
    max_temp_c: float = Field(ge=-80, le=100)
    max_humidity_pct: float = Field(gt=0, le=100)
    max_vibration_g: float = Field(ge=0, le=100)
    contract_price_per_kg: float = Field(ge=0, le=1_000_000)
    logistics_cost: float = Field(default=0, ge=0, le=100_000_000)


class ReplayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event: dict[str, Any] | None = None


class ResolutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    note: str = Field(min_length=1, max_length=1000)


def require_api_key(authorization: str | None = Header(default=None)) -> None:
    expected = os.environ.get("ATMOSYNC_API_KEY", "")
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Write API is not configured.",
        )
    if (
        not authorization
        or not authorization.startswith("Bearer ")
        or not secrets.compare_digest(authorization[7:], expected)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid bearer token is required.",
        )


@app.get("/api/health")
def health(response: Response) -> dict[str, str]:
    try:
        with connect_database() as connection:
            connection.execute("SELECT 1")
    except psycopg.Error as error:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {
            "status": "degraded",
            "postgres": "unavailable",
            "error_type": type(error).__name__,
        }
    return {"status": "ok", "postgres": "ok"}


@app.post(
    "/api/v1/containers",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_key)],
)
def register_container(container: ContainerRegistration) -> dict[str, Any]:
    if container.max_temp_c < container.min_temp_c:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="max_temp_c must be greater than or equal to min_temp_c.",
        )

    values = container.model_dump()
    columns = ", ".join(values)
    placeholders = ", ".join(["%s"] * len(values))
    try:
        with connect_database() as connection:
            connection.execute(
                f"INSERT INTO containers ({columns}) VALUES ({placeholders})",
                tuple(values.values()),
            )
    except psycopg.Error as error:
        if getattr(error, "sqlstate", None) == "23505":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Container already exists.",
            ) from error
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Container registration could not be persisted.",
        ) from error

    return {
        **values,
        "status": "registered",
        "registered_at": datetime.now(timezone.utc).isoformat(),
    }


@app.get(
    "/api/v1/containers/{container_id}/registration",
    dependencies=[Depends(require_api_key)],
)
def get_container_registration(container_id: str) -> dict[str, Any]:
    with connect_database() as connection:
        row = connection.execute(
            """
            SELECT container_id, product, quantity_kg, origin, destination,
                   currency, min_temp_c, max_temp_c, max_humidity_pct,
                   max_vibration_g, contract_price_per_kg, logistics_cost
            FROM containers
            WHERE container_id = %s
            """,
            (container_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Container not found.")
    return dict(row)


@app.get(
    "/api/v1/containers",
    dependencies=[Depends(require_api_key)],
)
def list_live_containers() -> list[dict[str, Any]]:
    with connect_database() as connection:
        rows = connection.execute(
            """
            SELECT c.container_id, c.product, c.origin, c.destination,
                   r.event_id AS latest_event_id,
                   r.event_time AS last_reading_at,
                   r.temperature_c, r.humidity_pct, r.vibration_g,
                   CASE
                     WHEN r.event_id IS NULL THEN 'no_data'
                     ELSE 'sensor_data_available'
                   END AS operational_status
            FROM containers AS c
            LEFT JOIN LATERAL (
                SELECT event_id, event_time, temperature_c, humidity_pct,
                       vibration_g
                FROM sensor_readings
                WHERE container_id = c.container_id
                ORDER BY event_time DESC, received_at DESC
                LIMIT 1
            ) AS r ON TRUE
            ORDER BY c.container_id
            """
        ).fetchall()
    return [dict(row) for row in rows]


@app.get(
    "/api/v1/dead-letters",
    dependencies=[Depends(require_api_key)],
)
def list_dead_letters(limit: int = 100) -> dict[str, Any]:
    if not 1 <= limit <= 1000:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 1000.")
    with connect_database() as connection:
        rows = connection.execute(
            """
            SELECT dead_letter_id, source_topic, source_partition, source_offset,
                   error_type, error_message, status, replay_count, created_at,
                   last_replayed_at, resolution_note, resolved_at
            FROM dead_letter_events
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (limit,),
        ).fetchall()
        pending_outbox = connection.execute(
            "SELECT COUNT(*) AS count FROM event_outbox WHERE delivered_at IS NULL"
        ).fetchone()
    return {
        "items": [dict(row) for row in rows],
        "pending_outbox_count": pending_outbox["count"],
    }


@app.get(
    "/api/v1/outbox",
    dependencies=[Depends(require_api_key)],
)
def list_pending_outbox(limit: int = 100) -> dict[str, Any]:
    if not 1 <= limit <= 1000:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 1000.")
    with connect_database() as connection:
        rows = connection.execute(
            """
            SELECT outbox_id, event_id, destination, attempts, available_at,
                   locked_until, last_error, created_at
            FROM event_outbox
            WHERE delivered_at IS NULL
            ORDER BY available_at, outbox_id
            LIMIT %s
            """,
            (limit,),
        ).fetchall()
    return {"items": [dict(row) for row in rows]}


@app.post(
    "/api/v1/dead-letters/{dead_letter_id}/replay",
    dependencies=[Depends(require_api_key)],
)
def replay_dead_letter(
    dead_letter_id: int,
    request: ReplayRequest,
) -> dict[str, Any]:
    with connect_database() as connection:
        with connection.transaction():
            row = connection.execute(
                """
                SELECT dead_letter_id, raw_payload, status
                FROM dead_letter_events
                WHERE dead_letter_id = %s
                FOR UPDATE
                """,
                (dead_letter_id,),
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Dead-letter event not found.")
            if row["status"] == "replay_queued":
                raise HTTPException(
                    status_code=409,
                    detail="A replay is already queued for this dead-letter event.",
                )

            event = request.event
            if event is None:
                try:
                    event = json.loads(row["raw_payload"] or "")
                except json.JSONDecodeError as error:
                    raise HTTPException(
                        status_code=422,
                        detail="Provide a corrected event; the stored payload is not JSON.",
                    ) from error
            validation = validate_sensor_event(event)
            if not validation["is_valid"]:
                raise HTTPException(
                    status_code=422,
                    detail={"message": "Replay event is invalid.", "errors": validation["errors"]},
                )

            try:
                event_id = str(UUID(event["event_id"]))
            except (TypeError, ValueError) as error:
                raise HTTPException(
                    status_code=422,
                    detail="Replay event must retain a valid event_id.",
                ) from error
            connection.execute(
                """
                INSERT INTO event_outbox
                    (event_id, destination, message_key, payload)
                VALUES (%s, 'kafka:sensor.raw', %s, %s::jsonb)
                ON CONFLICT (destination, event_id) DO UPDATE
                SET message_key = EXCLUDED.message_key,
                    payload = EXCLUDED.payload,
                    attempts = 0,
                    available_at = NOW(),
                    locked_until = NULL,
                    delivered_at = NULL,
                    last_error = NULL
                """,
                (
                    event_id,
                    event["container_id"],
                    json.dumps(event, separators=(",", ":"), allow_nan=False),
                ),
            )
            connection.execute(
                """
                UPDATE dead_letter_events
                SET status = 'replay_queued',
                    replay_count = replay_count + 1,
                    last_replayed_at = NOW(),
                    replay_event_id = %s
                WHERE dead_letter_id = %s
                """,
                (event_id, dead_letter_id),
            )
    return {"status": "replay_queued", "event_id": event_id}


@app.post(
    "/api/v1/dead-letters/{dead_letter_id}/resolve",
    dependencies=[Depends(require_api_key)],
)
def resolve_dead_letter(
    dead_letter_id: int,
    request: ResolutionRequest,
) -> dict[str, Any]:
    with connect_database() as connection:
        with connection.transaction():
            row = connection.execute(
                """
                SELECT status FROM dead_letter_events
                WHERE dead_letter_id = %s
                FOR UPDATE
                """,
                (dead_letter_id,),
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Dead-letter event not found.")
            if row["status"] == "replay_queued":
                raise HTTPException(
                    status_code=409,
                    detail="A replay is pending; reconcile it after delivery completes.",
                )
            if row["status"] == "resolved":
                return {"status": "resolved", "dead_letter_id": dead_letter_id}
            connection.execute(
                """
                UPDATE dead_letter_events
                SET status = 'resolved', resolution_note = %s, resolved_at = NOW()
                WHERE dead_letter_id = %s
                """,
                (request.note.strip(), dead_letter_id),
            )
    return {"status": "resolved", "dead_letter_id": dead_letter_id}
