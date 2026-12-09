"""Persist sensor.raw events and their outbox records before committing Kafka."""

import hashlib
import json
import logging
import os
import signal
import time
from datetime import datetime, timezone

from kafka import KafkaConsumer, TopicPartition
from kafka.errors import KafkaError
from kafka.structs import OffsetAndMetadata

from backend.db import connect_database
from pipeline.data_validator import validate_sensor_event


TOPIC = "sensor.raw"
CONSUMER_GROUP = "atmosync-postgres-writer-v1"
STOP = False
logger = logging.getLogger(__name__)


def _utc_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def _canonical_json(event: dict) -> str:
    return json.dumps(
        event,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _reject_nonstandard_json_constant(value: str):
    raise ValueError("Non-standard JSON value {} is not allowed.".format(value))


def _queue_dead_letter(
    connection,
    topic: str,
    partition: int,
    offset: int,
    raw_payload: str | None,
    error_type: str,
    error_message: str,
) -> None:
    event_id = None
    try:
        candidate = json.loads(raw_payload or "")
        if isinstance(candidate, dict) and isinstance(candidate.get("event_id"), str):
            event_id = candidate["event_id"]
    except json.JSONDecodeError:
        pass

    if event_id is not None:
        connection.execute(
            """
            UPDATE dead_letter_events
            SET status = 'open'
            WHERE status = 'replay_queued'
              AND (event_id = %s OR replay_event_id = %s)
            """,
            (event_id, event_id),
        )

    dead_letter = connection.execute(
        """
        INSERT INTO dead_letter_events (
            source_topic, source_partition, source_offset, raw_payload,
            event_id, error_type, error_message
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (source_topic, source_partition, source_offset) DO NOTHING
        RETURNING dead_letter_id
        """,
        (
            topic,
            partition,
            offset,
            raw_payload,
            event_id,
            error_type,
            error_message[:1000],
        ),
    ).fetchone()

    dead_letter_id = dead_letter["dead_letter_id"] if dead_letter else None
    if dead_letter_id is None:
        dead_letter = connection.execute(
            """
            SELECT dead_letter_id FROM dead_letter_events
            WHERE source_topic = %s AND source_partition = %s AND source_offset = %s
            """,
            (topic, partition, offset),
        ).fetchone()
        dead_letter_id = dead_letter["dead_letter_id"]

    envelope = {
        "dead_letter_id": dead_letter_id,
        "source_topic": topic,
        "source_partition": partition,
        "source_offset": offset,
        "raw_payload": raw_payload,
        "error_type": error_type,
        "error_message": error_message[:1000],
        "failed_at": datetime.now(timezone.utc).isoformat(),
    }
    connection.execute(
        """
        INSERT INTO event_outbox (event_id, destination, message_key, payload)
        VALUES (%s, 'kafka:sensor.dead_letter', %s, %s::jsonb)
        ON CONFLICT (destination, event_id) DO NOTHING
        """,
        (
            "dead-letter:{}:{}:{}".format(topic, partition, offset),
            "dead-letter-{}".format(dead_letter_id),
            json.dumps(envelope, separators=(",", ":"), allow_nan=False),
        ),
    )


def persist_sensor_message(
    connection,
    topic: str,
    partition: int,
    offset: int,
    raw_value: bytes | None,
) -> str:
    """Persist a valid event or a monitored DLQ record in one PG transaction."""
    raw_payload = (
        raw_value.decode("utf-8", errors="replace") if raw_value is not None else None
    )
    try:
        event = json.loads(
            raw_payload or "",
            parse_constant=_reject_nonstandard_json_constant,
        )
        if not isinstance(event, dict):
            raise ValueError("Kafka event must be a JSON object.")
    except (json.JSONDecodeError, ValueError) as error:
        with connection.transaction():
            _queue_dead_letter(
                connection,
                topic,
                partition,
                offset,
                raw_payload,
                type(error).__name__,
                "Kafka payload must be a JSON object.",
            )
        return "dead_letter"

    validation = validate_sensor_event(event)
    if not validation["is_valid"]:
        with connection.transaction():
            _queue_dead_letter(
                connection,
                topic,
                partition,
                offset,
                raw_payload,
                "ValidationError",
                "; ".join(validation["errors"]),
            )
        return "dead_letter"

    canonical = _canonical_json(event)
    payload_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    event_id = event["event_id"]
    with connection.transaction():
        container = connection.execute(
            "SELECT product FROM containers WHERE container_id = %s",
            (event["container_id"],),
        ).fetchone()
        if container is None:
            _queue_dead_letter(
                connection,
                topic,
                partition,
                offset,
                raw_payload,
                "MissingContainerError",
                "Sensor event references an unregistered container.",
            )
            return "dead_letter"
        if container["product"] != event["product"]:
            _queue_dead_letter(
                connection,
                topic,
                partition,
                offset,
                raw_payload,
                "MetadataMismatchError",
                "Sensor event product does not match registered container metadata.",
            )
            return "dead_letter"

        inserted = connection.execute(
            """
            INSERT INTO sensor_readings (
                event_id, container_id, product, event_time, temperature_c,
                humidity_pct, vibration_g, source, payload, payload_sha256
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
            ON CONFLICT (event_id) DO NOTHING
            RETURNING event_id
            """,
            (
                event_id,
                event["container_id"],
                event["product"],
                _utc_datetime(event["timestamp"]),
                event["temperature"],
                event["humidity"],
                event["vibration"],
                event["source"],
                canonical,
                payload_hash,
            ),
        ).fetchone()
        if inserted is None:
            existing = connection.execute(
                "SELECT payload_sha256 FROM sensor_readings WHERE event_id = %s",
                (event_id,),
            ).fetchone()
            existing_hash = (
                existing["payload_sha256"]
                if existing is not None
                else None
            )
            if (
                isinstance(existing_hash, str)
                and existing_hash.strip() == payload_hash
            ):
                connection.execute(
                    """
                    UPDATE dead_letter_events
                    SET status = 'resolved'
                    WHERE status = 'replay_queued'
                      AND (event_id = %s OR replay_event_id = %s)
                    """,
                    (event_id, event_id),
                )
                return "duplicate"
            _queue_dead_letter(
                connection,
                topic,
                partition,
                offset,
                raw_payload,
                "EventIdConflictError",
                "event_id already exists with a different sensor payload.",
            )
            return "dead_letter"

        connection.execute(
            """
            INSERT INTO event_outbox (event_id, destination, message_key, payload)
            VALUES (%s, 'snowflake', %s, %s::jsonb)
            ON CONFLICT (destination, event_id) DO NOTHING
            """,
            (event_id, event["container_id"], canonical),
        )
        connection.execute(
            """
            UPDATE dead_letter_events
            SET status = 'resolved'
            WHERE status = 'replay_queued'
              AND (event_id = %s OR replay_event_id = %s)
            """,
            (event_id, event_id),
        )
    return "persisted"


def _stop_worker(*_args) -> None:
    global STOP
    STOP = True


def main() -> int:
    global STOP
    STOP = False
    signal.signal(signal.SIGINT, _stop_worker)
    signal.signal(signal.SIGTERM, _stop_worker)

    consumer = KafkaConsumer(
        TOPIC,
        bootstrap_servers=os.environ.get(
            "KAFKA_BOOTSTRAP_SERVERS", "kafka:19092"
        ),
        group_id=CONSUMER_GROUP,
        auto_offset_reset="earliest",
        enable_auto_commit=False,
        value_deserializer=None,
        consumer_timeout_ms=1000,
    )
    logger.info("Consuming %s; offsets follow committed PostgreSQL transactions.", TOPIC)
    try:
        while not STOP:
            batches = consumer.poll(timeout_ms=1000, max_records=1)
            for messages in batches.values():
                for message in messages:
                    try:
                        with connect_database() as connection:
                            result = persist_sensor_message(
                                connection,
                                message.topic,
                                message.partition,
                                message.offset,
                                message.value,
                            )
                    except Exception as error:
                        logger.error(
                            "PostgreSQL processing failed for %s/%s/%s (%s); "
                            "Kafka offset was not committed.",
                            message.topic,
                            message.partition,
                            message.offset,
                            type(error).__name__,
                        )
                        consumer.seek(
                            TopicPartition(message.topic, message.partition),
                            message.offset,
                        )
                        time.sleep(1)
                        break

                    try:
                        consumer.commit(
                            {
                                TopicPartition(message.topic, message.partition):
                                    OffsetAndMetadata(message.offset + 1, "")
                            }
                        )
                    except KafkaError as error:
                        logger.error(
                            "Kafka offset commit failed for %s/%s/%s (%s); "
                            "the durable event will be retried.",
                            message.topic,
                            message.partition,
                            message.offset,
                            type(error).__name__,
                        )
                        consumer.seek(
                            TopicPartition(message.topic, message.partition),
                            message.offset,
                        )
                        time.sleep(1)
                        break
                    logger.info(
                        "Processed %s/%s/%s as %s.",
                        message.topic,
                        message.partition,
                        message.offset,
                        result,
                    )
    except KafkaError as error:
        logger.error("Kafka worker stopped after a broker error (%s).", type(error).__name__)
        return 1
    finally:
        consumer.close()
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    raise SystemExit(main())
