"""Unit tests for durable PostgreSQL/Kafka/Snowflake handoff behavior."""

import json
from unittest.mock import MagicMock, call, patch

from kafka import TopicPartition
from kafka.structs import OffsetAndMetadata

from backend import outbox_relay, worker
from pipeline.snowflake_writer import SnowflakeWriterError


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


def _connection_with_results(*results):
    connection = MagicMock()

    def execute(*_args, **_kwargs):
        result = results.pop(0)
        cursor = MagicMock()
        cursor.fetchone.return_value = result
        return cursor

    results = list(results)
    connection.execute.side_effect = execute
    return connection


def test_persists_sensor_row_and_snowflake_outbox_in_one_transaction():
    connection = _connection_with_results(
        {"product": EVENT["product"]},
        {"event_id": EVENT["event_id"]},
        None,
        None,
    )

    result = worker.persist_sensor_message(
        connection,
        "sensor.raw",
        0,
        12,
        json.dumps(EVENT).encode("utf-8"),
    )

    assert result == "persisted"
    assert connection.transaction.call_count == 1
    sql_calls = [call.args[0] for call in connection.execute.call_args_list]
    assert any("INSERT INTO sensor_readings" in sql for sql in sql_calls)
    outbox_call = next(
        call
        for call in connection.execute.call_args_list
        if "INSERT INTO event_outbox" in call.args[0]
    )
    assert outbox_call.args[1][0] == EVENT["event_id"]
    assert outbox_call.args[1][1] == "CONTAINER-001"


def test_same_event_id_and_same_payload_is_idempotent():
    connection = _connection_with_results(
        {"product": EVENT["product"]},
        None,
        {"payload_sha256": worker.hashlib.sha256(
            worker._canonical_json(EVENT).encode("utf-8")
        ).hexdigest()},
        None,
    )

    result = worker.persist_sensor_message(
        connection,
        "sensor.raw",
        0,
        13,
        json.dumps(EVENT).encode("utf-8"),
    )

    assert result == "duplicate"
    assert not any(
        "INSERT INTO event_outbox" in call.args[0]
        for call in connection.execute.call_args_list
    )


def test_reused_event_id_with_changed_payload_is_dead_lettered():
    connection = _connection_with_results(
        {"product": EVENT["product"]},
        None,
        {"payload_sha256": "f" * 64},
        None,
        {"dead_letter_id": 11},
        None,
    )

    result = worker.persist_sensor_message(
        connection,
        "sensor.raw",
        0,
        14,
        json.dumps(EVENT).encode("utf-8"),
    )

    assert result == "dead_letter"
    assert any(
        "EventIdConflictError" in str(call.args[1])
        for call in connection.execute.call_args_list
        if "INSERT INTO dead_letter_events" in call.args[0]
    )


def test_existing_event_without_payload_fingerprint_requires_reconciliation():
    connection = _connection_with_results(
        {"product": EVENT["product"]},
        None,
        {"payload_sha256": None},
        None,
        {"dead_letter_id": 12},
        None,
    )

    result = worker.persist_sensor_message(
        connection,
        "sensor.raw",
        0,
        15,
        json.dumps(EVENT).encode("utf-8"),
    )

    assert result == "dead_letter"
    assert any(
        "EventIdConflictError" in str(call.args[1])
        for call in connection.execute.call_args_list
        if "INSERT INTO dead_letter_events" in call.args[0]
    )


def test_missing_container_is_durably_dead_lettered():
    connection = _connection_with_results(
        None,
        None,
        {"dead_letter_id": 7},
        None,
        None,
    )

    result = worker.persist_sensor_message(
        connection,
        "sensor.raw",
        1,
        44,
        json.dumps(EVENT).encode("utf-8"),
    )

    assert result == "dead_letter"
    dead_letter_call = connection.execute.call_args_list[2]
    assert "INSERT INTO dead_letter_events" in dead_letter_call.args[0]
    assert dead_letter_call.args[1][4] == EVENT["event_id"]
    assert any(
        "kafka:sensor.dead_letter" in call.args[0]
        for call in connection.execute.call_args_list
    )


def test_invalid_json_is_durably_dead_lettered():
    connection = _connection_with_results({"dead_letter_id": 8}, None)

    result = worker.persist_sensor_message(
        connection,
        "sensor.raw",
        1,
        45,
        b'{"incomplete":',
    )

    assert result == "dead_letter"
    assert connection.transaction.call_count == 1
    assert "INSERT INTO dead_letter_events" in connection.execute.call_args_list[0].args[0]


def test_kafka_offset_is_committed_only_after_postgres_processing():
    message = MagicMock()
    message.topic = "sensor.raw"
    message.partition = 0
    message.offset = 21
    message.value = json.dumps(EVENT).encode("utf-8")
    consumer = MagicMock()
    poll_count = 0

    def poll(**_kwargs):
        nonlocal poll_count
        poll_count += 1
        if poll_count == 1:
            return {TopicPartition("sensor.raw", 0): [message]}
        worker.STOP = True
        return {}

    consumer.poll.side_effect = poll
    with (
        patch("backend.worker.KafkaConsumer", return_value=consumer),
        patch("backend.worker.connect_database"),
        patch("backend.worker.persist_sensor_message", return_value="persisted"),
        patch("backend.worker.signal.signal"),
    ):
        assert worker.main() == 0

    consumer.commit.assert_called_once_with(
        {TopicPartition("sensor.raw", 0): OffsetAndMetadata(22, "")}
    )
    consumer.seek.assert_not_called()


def test_kafka_commit_advances_only_the_durably_processed_partition():
    messages = []
    for partition, offset in ((0, 31), (1, 47)):
        message = MagicMock()
        message.topic = "sensor.raw"
        message.partition = partition
        message.offset = offset
        message.value = json.dumps(EVENT).encode("utf-8")
        messages.append(message)

    consumer = MagicMock()
    poll_count = 0

    def poll(**_kwargs):
        nonlocal poll_count
        poll_count += 1
        if poll_count == 1:
            return {
                TopicPartition("sensor.raw", message.partition): [message]
                for message in messages
            }
        worker.STOP = True
        return {}

    consumer.poll.side_effect = poll
    with (
        patch("backend.worker.KafkaConsumer", return_value=consumer),
        patch("backend.worker.connect_database"),
        patch("backend.worker.persist_sensor_message", return_value="persisted"),
        patch("backend.worker.signal.signal"),
    ):
        assert worker.main() == 0

    consumer.commit.assert_has_calls(
        [
            call({TopicPartition("sensor.raw", 0): OffsetAndMetadata(32, "")}),
            call({TopicPartition("sensor.raw", 1): OffsetAndMetadata(48, "")}),
        ]
    )
    assert consumer.commit.call_count == 2


def test_postgres_failure_does_not_commit_kafka_offset():
    message = MagicMock()
    message.topic = "sensor.raw"
    message.partition = 0
    message.offset = 22
    message.value = json.dumps(EVENT).encode("utf-8")
    consumer = MagicMock()
    poll_count = 0

    def poll(**_kwargs):
        nonlocal poll_count
        poll_count += 1
        if poll_count == 1:
            return {TopicPartition("sensor.raw", 0): [message]}
        worker.STOP = True
        return {}

    consumer.poll.side_effect = poll
    database_context = MagicMock()
    with (
        patch("backend.worker.KafkaConsumer", return_value=consumer),
        patch("backend.worker.connect_database", return_value=database_context),
        patch(
            "backend.worker.persist_sensor_message",
            side_effect=RuntimeError("database unavailable"),
        ),
        patch("backend.worker.time.sleep"),
        patch("backend.worker.signal.signal"),
    ):
        assert worker.main() == 0

    consumer.commit.assert_not_called()
    consumer.seek.assert_called_once_with(
        TopicPartition("sensor.raw", 0),
        22,
    )


def test_outbox_snowflake_failure_remains_retryable():
    row = {
        "outbox_id": 19,
        "event_id": EVENT["event_id"],
        "destination": "snowflake",
        "message_key": "CONTAINER-001",
        "payload": EVENT,
        "attempts": 0,
    }
    snowflake_writer = MagicMock()
    snowflake_writer.insert_reading.side_effect = SnowflakeWriterError(
        "Snowflake insert failed."
    )

    with (
        patch("backend.outbox_relay.claim_outbox_batch", return_value=[row]),
        patch("backend.outbox_relay.mark_failed") as mark_failed,
        patch("backend.outbox_relay.mark_delivered") as mark_delivered,
    ):
        delivered, retried, _writer = outbox_relay.relay_once(
            MagicMock(),
            snowflake_writer,
        )

    assert (delivered, retried) == (0, 1)
    mark_failed.assert_called_once()
    mark_delivered.assert_not_called()


def test_outbox_retry_delay_is_exponential_and_capped():
    assert [outbox_relay.retry_delay_seconds(attempts) for attempts in (0, 1, 8, 9, 100)] == [
        1,
        2,
        256,
        300,
        300,
    ]


def test_mark_failed_persists_retry_delay_and_safe_diagnostic():
    connection = MagicMock()
    connection.__enter__.return_value = connection
    error = SnowflakeWriterError(
        "Snowflake insert failed: SAML provider rejected the request."
    )

    with patch(
        "backend.outbox_relay.connect_database",
        return_value=connection,
    ):
        outbox_relay.mark_failed(22, 100, error)

    sql, parameters = connection.execute.call_args.args
    assert "available_at = NOW()" in sql
    assert parameters[0] == 300
    assert parameters[1] == (
        "SnowflakeWriterError: Snowflake insert failed: "
        "SAML provider rejected the request."
    )
    assert parameters[2] == 22


def test_dead_letter_kafka_publish_is_acknowledged_before_outbox_delivery():
    row = {
        "outbox_id": 20,
        "event_id": "dead-letter:sensor.raw:0:23",
        "destination": "kafka:sensor.dead_letter",
        "message_key": "dead-letter-9",
        "payload": {"source_topic": "sensor.raw"},
        "attempts": 0,
    }
    producer = MagicMock()

    with (
        patch("backend.outbox_relay.claim_outbox_batch", return_value=[row]),
        patch("backend.outbox_relay.mark_failed") as mark_failed,
        patch("backend.outbox_relay.mark_delivered") as mark_delivered,
    ):
        result = outbox_relay.relay_once(producer)

    assert result == (1, 0, None)
    producer.send.assert_called_once_with(
        "sensor.dead_letter",
        key="dead-letter-9",
        value={"source_topic": "sensor.raw"},
    )
    producer.send.return_value.get.assert_called_once_with(timeout=15)
    mark_delivered.assert_called_once_with(20)
    mark_failed.assert_not_called()


def test_dead_letter_kafka_delivery_failure_is_left_pending():
    from kafka.errors import KafkaTimeoutError

    row = {
        "outbox_id": 21,
        "event_id": "dead-letter:sensor.raw:0:24",
        "destination": "kafka:sensor.dead_letter",
        "message_key": "dead-letter-10",
        "payload": {"source_topic": "sensor.raw"},
        "attempts": 2,
    }
    producer = MagicMock()
    producer.send.return_value.get.side_effect = KafkaTimeoutError(
        "delivery timeout"
    )

    with (
        patch("backend.outbox_relay.claim_outbox_batch", return_value=[row]),
        patch("backend.outbox_relay.mark_failed") as mark_failed,
        patch("backend.outbox_relay.mark_delivered") as mark_delivered,
    ):
        result = outbox_relay.relay_once(producer)

    assert result == (0, 1, None)
    mark_failed.assert_called_once_with(21, 2, producer.send.return_value.get.side_effect)
    mark_delivered.assert_not_called()
