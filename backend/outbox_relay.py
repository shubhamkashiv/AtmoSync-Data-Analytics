"""Retry PostgreSQL outbox deliveries to Snowflake and the Kafka dead-letter topic."""

import logging
import os
import signal
import time

from kafka import KafkaProducer
from kafka.errors import KafkaError
from kafka.serializer import DefaultSerializer, JsonSerializer

from backend.db import connect_database
from pipeline.snowflake_writer import (
    SnowflakeConfigurationError,
    SnowflakeWriter,
    SnowflakeWriterError,
)


POLL_INTERVAL_SECONDS = 2
OUTBOX_BATCH_SIZE = 25
LEASE_SECONDS = 120
MAX_BACKOFF_SECONDS = 300
STOP = False
logger = logging.getLogger(__name__)


def retry_delay_seconds(attempts: int) -> int:
    """Return a capped exponential delay while keeping records retryable."""
    exponent = min(max(attempts, 0), 9)
    return min(2 ** exponent, MAX_BACKOFF_SECONDS)


def claim_outbox_batch() -> list[dict]:
    with connect_database() as connection:
        rows = connection.execute(
            """
            WITH ready AS (
                SELECT outbox_id
                FROM event_outbox
                WHERE delivered_at IS NULL
                  AND available_at <= NOW()
                  AND (locked_until IS NULL OR locked_until < NOW())
                ORDER BY outbox_id
                FOR UPDATE SKIP LOCKED
                LIMIT %s
            )
            UPDATE event_outbox AS outbox
            SET locked_until = NOW() + (%s * INTERVAL '1 second')
            FROM ready
            WHERE outbox.outbox_id = ready.outbox_id
            RETURNING outbox.outbox_id, outbox.event_id, outbox.destination,
                      outbox.message_key, outbox.payload, outbox.attempts
            """,
            (OUTBOX_BATCH_SIZE, LEASE_SECONDS),
        ).fetchall()
    return [dict(row) for row in rows]


def mark_delivered(outbox_id: int) -> None:
    with connect_database() as connection:
        connection.execute(
            """
            UPDATE event_outbox
            SET delivered_at = NOW(), locked_until = NULL, last_error = NULL
            WHERE outbox_id = %s
            """,
            (outbox_id,),
        )


def mark_failed(outbox_id: int, attempts: int, error: Exception) -> None:
    next_attempt = retry_delay_seconds(attempts)
    detail = (
        str(error)
        if isinstance(error, (SnowflakeWriterError, SnowflakeConfigurationError))
        else "delivery failed"
    )
    safe_error = "{}: {}".format(type(error).__name__, detail)[:300]
    with connect_database() as connection:
        connection.execute(
            """
            UPDATE event_outbox
            SET attempts = attempts + 1,
                available_at = NOW() + (%s * INTERVAL '1 second'),
                locked_until = NULL,
                last_error = %s
            WHERE outbox_id = %s
            """,
            (next_attempt, safe_error, outbox_id),
        )


def _deliver_kafka(producer: KafkaProducer, row: dict) -> None:
    destination = row["destination"]
    topic = destination.removeprefix("kafka:")
    producer.send(
        topic,
        key=row["message_key"],
        value=row["payload"],
    ).get(timeout=15)


def relay_once(
    producer: KafkaProducer,
    snowflake_writer=None,
) -> tuple[int, int, object | None]:
    """Attempt a batch and return delivery counts plus the reusable writer."""
    delivered = 0
    retried = 0
    for row in claim_outbox_batch():
        try:
            if row["destination"] == "snowflake":
                if snowflake_writer is None:
                    snowflake_writer = SnowflakeWriter()
                snowflake_writer.insert_reading(row["payload"])
            elif row["destination"].startswith("kafka:"):
                _deliver_kafka(producer, row)
            else:
                raise ValueError("Unsupported outbox destination.")
        except (
            KafkaError,
            SnowflakeConfigurationError,
            SnowflakeWriterError,
            OSError,
            ValueError,
        ) as error:
            mark_failed(row["outbox_id"], row["attempts"], error)
            detail = (
                str(error)
                if isinstance(
                    error,
                    (SnowflakeWriterError, SnowflakeConfigurationError),
                )
                else "delivery failed"
            )
            logger.warning(
                "Outbox item %s remains pending: %s: %s",
                row["outbox_id"],
                type(error).__name__,
                detail[:300],
            )
            retried += 1
        else:
            mark_delivered(row["outbox_id"])
            delivered += 1
    return delivered, retried, snowflake_writer


def _stop_relay(*_args) -> None:
    global STOP
    STOP = True


def main() -> int:
    global STOP
    STOP = False
    signal.signal(signal.SIGINT, _stop_relay)
    signal.signal(signal.SIGTERM, _stop_relay)
    producer = KafkaProducer(
        bootstrap_servers=os.environ.get(
            "KAFKA_BOOTSTRAP_SERVERS", "kafka:19092"
        ),
        acks="all",
        retries=5,
        key_serializer=DefaultSerializer(),
        value_serializer=JsonSerializer(),
    )
    snowflake_writer = None
    try:
        while not STOP:
            try:
                delivered, retried, snowflake_writer = relay_once(
                    producer,
                    snowflake_writer,
                )
            except Exception as error:
                logger.error(
                    "Outbox relay cycle failed (%s); records remain durable.",
                    type(error).__name__,
                )
                delivered, retried = 0, 0
            if not delivered and not retried:
                time.sleep(POLL_INTERVAL_SECONDS)
    except KafkaError as error:
        logger.error("Outbox relay stopped after a broker error (%s).", type(error).__name__)
        return 1
    finally:
        producer.close(timeout=10)
        if snowflake_writer is not None:
            try:
                snowflake_writer.close()
            except SnowflakeWriterError:
                logger.error("Could not close the Snowflake connection.")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    raise SystemExit(main())
