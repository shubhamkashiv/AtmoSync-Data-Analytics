"""Tests for Kafka consumer deserialization and malformed messages."""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from kafka.serializer import Deserializer

from pipeline import kafka_consumer


class KafkaConsumerDeserializationTests(unittest.TestCase):
    @patch("pipeline.kafka_consumer.SnowflakeWriter")
    @patch("pipeline.kafka_consumer.KafkaConsumer")
    def test_uses_compatible_deserializers_for_null_keys_and_json(
        self,
        kafka_consumer_mock,
        snowflake_writer_mock,
    ):
        consumer = MagicMock()
        consumer.__iter__.return_value = iter([])
        kafka_consumer_mock.return_value = consumer

        result = kafka_consumer.main()

        self.assertEqual(result, 0)
        consumer.close.assert_called_once_with()
        snowflake_writer_mock.return_value.close.assert_called_once_with()
        config = kafka_consumer_mock.call_args.kwargs
        key_deserializer = config["key_deserializer"]
        value_deserializer = config["value_deserializer"]

        self.assertIsInstance(key_deserializer, Deserializer)
        self.assertIsInstance(value_deserializer, Deserializer)
        self.assertIsNone(key_deserializer.deserialize(kafka_consumer.TOPIC, [], None))
        self.assertEqual(
            key_deserializer.deserialize(
                kafka_consumer.TOPIC,
                [],
                b"CONTAINER-001",
            ),
            "CONTAINER-001",
        )
        self.assertEqual(
            value_deserializer.deserialize(
                kafka_consumer.TOPIC,
                [],
                b'{"container_id": "CONTAINER-001", "temperature": 4.82}',
            ),
            {"container_id": "CONTAINER-001", "temperature": 4.82},
        )

    @patch("pipeline.kafka_consumer.logger.error")
    @patch("pipeline.kafka_consumer.SnowflakeWriter")
    @patch("pipeline.kafka_consumer.KafkaConsumer")
    def test_does_not_commit_malformed_message_or_skip_its_offset(
        self,
        kafka_consumer_mock,
        snowflake_writer_mock,
        logger_error_mock,
    ):
        deserializer = kafka_consumer.SensorReadingJsonDeserializer()
        malformed_value = deserializer.deserialize(
            kafka_consumer.TOPIC,
            [],
            b'{"container_id": "CONTAINER-001",',
        )
        valid_value = {
            "container_id": "CONTAINER-002",
            "timestamp": "2026-11-23T21:32:27.431",
            "temperature": 5.1,
            "humidity": 72.16,
            "vibration": 0.21,
        }
        messages = [
            SimpleNamespace(
                topic=kafka_consumer.TOPIC,
                partition=2,
                offset=17,
                key="CONTAINER-001",
                value=malformed_value,
            ),
            SimpleNamespace(
                topic=kafka_consumer.TOPIC,
                partition=2,
                offset=18,
                key="CONTAINER-002",
                value=valid_value,
            ),
        ]
        consumer = MagicMock()
        consumer.__iter__.return_value = iter(messages)
        kafka_consumer_mock.return_value = consumer

        with patch("builtins.print") as print_mock:
            result = kafka_consumer.main()

        self.assertEqual(result, 1)
        consumer.close.assert_called_once_with()
        self.assertFalse(kafka_consumer_mock.call_args.kwargs["enable_auto_commit"])
        logger_error_mock.assert_called_once()
        logged_details = " ".join(
            str(argument) for argument in logger_error_mock.call_args.args
        )
        self.assertIn(kafka_consumer.TOPIC, logged_details)
        self.assertIn("partition=%s offset=%s", logged_details)
        self.assertIn("Malformed JSON message", logged_details)
        printed_output = "\n".join(str(args[0]) for args, _ in print_mock.call_args_list)
        self.assertNotIn("CONTAINER-002", printed_output)
        self.assertEqual(consumer.commit.call_count, 0)
        snowflake_writer_mock.return_value.insert_reading.assert_not_called()

    @patch("pipeline.kafka_consumer.SnowflakeWriter")
    @patch("pipeline.kafka_consumer.KafkaConsumer")
    def test_missing_snowflake_configuration_prevents_message_commits(
        self,
        kafka_consumer_mock,
        snowflake_writer_mock,
    ):
        consumer = MagicMock()
        consumer.__iter__.return_value = iter([])
        kafka_consumer_mock.return_value = consumer
        snowflake_writer_mock.side_effect = (
            kafka_consumer.SnowflakeConfigurationError("missing configuration")
        )

        self.assertEqual(kafka_consumer.main(), 1)

        consumer.commit.assert_not_called()
        consumer.close.assert_called_once_with()

    @patch("pipeline.kafka_consumer.SnowflakeWriter")
    @patch("pipeline.kafka_consumer.KafkaConsumer")
    def test_persists_valid_readings_and_closes_writer(
        self,
        kafka_consumer_mock,
        snowflake_writer_mock,
    ):
        reading = {
            "container_id": "CONTAINER-002",
            "timestamp": "2026-11-23T21:32:27.431",
            "temperature": 5.1,
            "humidity": 72.16,
            "vibration": 0.21,
        }
        consumer = MagicMock()
        consumer.__iter__.return_value = iter(
            [
                SimpleNamespace(
                    topic=kafka_consumer.TOPIC,
                    partition=2,
                    offset=18,
                    key="CONTAINER-002",
                    value=reading,
                )
            ]
        )
        kafka_consumer_mock.return_value = consumer
        writer = snowflake_writer_mock.return_value

        with patch("builtins.print"):
            result = kafka_consumer.main()

        self.assertEqual(result, 0)
        writer.insert_reading.assert_called_once_with(reading)
        writer.close.assert_called_once_with()
        consumer.commit.assert_called_once_with()
        consumer.close.assert_called_once_with()

    @patch("pipeline.kafka_consumer.SnowflakeWriter")
    @patch("pipeline.kafka_consumer.KafkaConsumer")
    def test_does_not_commit_message_when_snowflake_write_fails(
        self,
        kafka_consumer_mock,
        snowflake_writer_mock,
    ):
        reading = {
            "container_id": "CONTAINER-002",
            "timestamp": "2026-11-23T21:32:27.431",
            "temperature": 5.1,
            "humidity": 72.16,
            "vibration": 0.21,
        }
        consumer = MagicMock()
        consumer.__iter__.return_value = iter(
            [
                SimpleNamespace(
                    topic=kafka_consumer.TOPIC,
                    partition=2,
                    offset=18,
                    key="CONTAINER-002",
                    value=reading,
                )
            ]
        )
        kafka_consumer_mock.return_value = consumer
        writer = snowflake_writer_mock.return_value
        writer.insert_reading.side_effect = kafka_consumer.SnowflakeWriterError(
            "Snowflake insert failed."
        )

        with patch("builtins.print"):
            result = kafka_consumer.main()

        self.assertEqual(result, 1)
        consumer.commit.assert_not_called()
        consumer.close.assert_called_once_with()
        writer.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
