"""Tests for Kafka producer sensor-reading validation."""

import json
import unittest
from unittest.mock import MagicMock, call, patch
from uuid import UUID

from kafka.errors import KafkaTimeoutError
from kafka.serializer import Serializer

from iot_simulator.container_metadata import DEMO_CONTAINER_METADATA
from iot_simulator.container_registration import RegistrationResult
from pipeline import kafka_producer


VERIFIED_REGISTRATIONS = [
    RegistrationResult(container_id, True, "registered metadata verified")
    for container_id in DEMO_CONTAINER_METADATA
]


class KafkaProducerValidationTests(unittest.TestCase):
    def test_missing_container_metadata_prevents_event_enrichment(self):
        with self.assertRaisesRegex(ValueError, "No registration metadata"):
            kafka_producer.build_sensor_event(
                {"container_id": "CONTAINER-UNKNOWN"}
            )

    @patch("pipeline.kafka_producer.KafkaProducer")
    def test_unverified_container_metadata_prevents_kafka_start(self, producer_mock):
        with (
            patch(
                "pipeline.kafka_producer.read_environment",
                return_value=("http://localhost:8001", "test-api-key"),
            ),
            patch(
                "pipeline.kafka_producer.verify_demo_containers",
                return_value=[
                    RegistrationResult(
                        "CONTAINER-001",
                        False,
                        "stored metadata does not match",
                    )
                ],
            ),
            patch("builtins.print"),
        ):
            result = kafka_producer.main()

        self.assertEqual(result, 1)
        producer_mock.assert_not_called()

    @patch("pipeline.kafka_producer.KafkaProducer")
    def test_uses_kafka_serializers_for_utf8_keys_and_json_values(
        self,
        kafka_producer_mock,
    ):
        producer = MagicMock()
        kafka_producer_mock.return_value = producer
        container_id = "CONTAINER-é"
        reading = {"container_id": container_id, "temperature": 4.82}

        with (
            patch("pipeline.kafka_producer.CONTAINER_IDS", ()),
            patch("pipeline.kafka_producer.READINGS_PER_CONTAINER", 0),
            patch(
                "pipeline.kafka_producer.read_environment",
                return_value=("http://localhost:8001", "test-api-key"),
            ),
            patch(
                "pipeline.kafka_producer.verify_demo_containers",
                return_value=VERIFIED_REGISTRATIONS,
            ),
            patch("builtins.print"),
        ):
            result = kafka_producer.main()

        self.assertEqual(result, 0)
        self.assertEqual(kafka_producer.TOPIC, "sensor.raw")
        producer.close.assert_called_once_with(timeout=10)
        config = kafka_producer_mock.call_args.kwargs
        key_serializer = config["key_serializer"]
        value_serializer = config["value_serializer"]

        self.assertIsInstance(key_serializer, Serializer)
        self.assertIsInstance(value_serializer, Serializer)
        self.assertEqual(
            key_serializer.serialize(kafka_producer.TOPIC, [], container_id),
            container_id.encode("utf-8"),
        )
        self.assertEqual(
            value_serializer.serialize(kafka_producer.TOPIC, [], reading),
            json.dumps(reading).encode("utf-8"),
        )

    @patch("pipeline.kafka_producer.time.sleep")
    @patch("pipeline.kafka_producer.generate_reading")
    @patch("pipeline.kafka_producer.create_sensor_state")
    @patch("pipeline.kafka_producer.validate_sensor_event")
    @patch("pipeline.kafka_producer.KafkaProducer")
    def test_only_valid_readings_are_sent_and_invalid_readings_do_not_stop_loop(
        self,
        kafka_producer_mock,
        validate_event_mock,
        create_sensor_state_mock,
        generate_reading_mock,
        sleep_mock,
    ):
        readings = [
            {
                "container_id": "CONTAINER-001",
                "timestamp": "2026-11-23T21:32:27.431+00:00",
                "temperature": 4.82,
                "humidity": 72.16,
                "vibration": 0.21,
            },
            {
                "container_id": "CONTAINER-002",
                "timestamp": "2026-11-23T21:32:28.431+00:00",
                "temperature": 5.12,
                "humidity": 70.16,
                "vibration": 0.22,
            },
            {
                "container_id": "CONTAINER-001",
                "timestamp": "2026-11-23T21:32:29.431+00:00",
                "temperature": 4.92,
                "humidity": 73.16,
                "vibration": 0.23,
            },
            {
                "container_id": "CONTAINER-002",
                "timestamp": "2026-11-23T21:32:30.431+00:00",
                "temperature": 5.22,
                "humidity": 71.16,
                "vibration": 0.24,
            },
        ]
        generate_reading_mock.side_effect = readings
        validate_event_mock.side_effect = [
            {"is_valid": True, "errors": []},
            {"is_valid": False, "errors": ["temperature must be numeric."]},
            {"is_valid": True, "errors": []},
            {"is_valid": False, "errors": ["humidity must be numeric."]},
        ]
        producer = MagicMock()
        producer.send.return_value.get.return_value = MagicMock(
            topic=kafka_producer.TOPIC,
            partition=0,
        )
        kafka_producer_mock.return_value = producer

        container_ids = ("CONTAINER-001", "CONTAINER-002")
        with (
            patch("pipeline.kafka_producer.CONTAINER_IDS", container_ids),
            patch("pipeline.kafka_producer.READINGS_PER_CONTAINER", 2),
            patch(
                "pipeline.kafka_producer.read_environment",
                return_value=("http://localhost:8001", "test-api-key"),
            ),
            patch(
                "pipeline.kafka_producer.verify_demo_containers",
                return_value=VERIFIED_REGISTRATIONS,
            ),
            patch("builtins.print") as print_mock,
        ):
            result = kafka_producer.main()

        self.assertEqual(result, 0)
        self.assertEqual(generate_reading_mock.call_count, 4)
        self.assertEqual(
            validate_event_mock.call_count,
            4,
        )
        self.assertEqual(producer.send.call_count, 2)
        events = [
            validation_call.args[0]
            for validation_call in validate_event_mock.call_args_list
        ]
        sent_events = [
            send_call.kwargs["value"]
            for send_call in producer.send.call_args_list
        ]
        self.assertEqual(sent_events, [events[0], events[2]])
        self.assertEqual(
            producer.send.call_args_list[0],
            call(kafka_producer.TOPIC, key="CONTAINER-001", value=events[0]),
        )
        for event, reading in zip(events, readings):
            self.assertEqual(event["container_id"], reading["container_id"])
            self.assertEqual(
                event["product"],
                DEMO_CONTAINER_METADATA[reading["container_id"]]["product"],
            )
            self.assertEqual(event["source"], "simulation")
            self.assertNotIn("location", event)
            self.assertEqual(
                event["timestamp"],
                reading["timestamp"],
            )
            self.assertEqual(
                str(UUID(event["event_id"])),
                event["event_id"],
            )
        producer.close.assert_called_once_with(timeout=10)
        sleep_mock.assert_called_once_with(
            kafka_producer.GENERATION_INTERVAL_SECONDS
        )
        printed_output = "\n".join(
            str(args[0]) for args, _ in print_mock.call_args_list
        )
        self.assertIn("CONTAINER-002", printed_output)
        self.assertIn("temperature must be numeric.", printed_output)
        self.assertIn("humidity must be numeric.", printed_output)
        self.assertIn(
            "total generated=4, valid sent=2, invalid rejected=2",
            printed_output,
        )

    @patch("pipeline.kafka_producer.time.sleep")
    @patch("pipeline.kafka_producer.validate_sensor_event")
    @patch("pipeline.kafka_producer.generate_reading")
    @patch("pipeline.kafka_producer.create_sensor_state")
    @patch("pipeline.kafka_producer.KafkaProducer")
    def test_retries_transient_send_with_same_event_and_event_id(
        self,
        kafka_producer_mock,
        create_sensor_state_mock,
        generate_reading_mock,
        validate_event_mock,
        sleep_mock,
    ):
        reading = {
            "container_id": "CONTAINER-001",
            "timestamp": "2026-11-23T21:32:27.431+00:00",
            "temperature": 4.82,
            "humidity": 72.16,
            "vibration": 0.21,
        }
        generate_reading_mock.return_value = reading
        validate_event_mock.return_value = {"is_valid": True, "errors": []}
        producer = MagicMock()
        failed_future = MagicMock()
        failed_future.get.side_effect = KafkaTimeoutError("temporary timeout")
        successful_future = MagicMock()
        successful_future.get.return_value = MagicMock(
            topic=kafka_producer.TOPIC,
            partition=0,
        )
        producer.send.side_effect = [failed_future, successful_future]
        kafka_producer_mock.return_value = producer

        with (
            patch("pipeline.kafka_producer.CONTAINER_IDS", ("CONTAINER-001",)),
            patch("pipeline.kafka_producer.READINGS_PER_CONTAINER", 1),
            patch(
                "pipeline.kafka_producer.read_environment",
                return_value=("http://localhost:8001", "test-api-key"),
            ),
            patch(
                "pipeline.kafka_producer.verify_demo_containers",
                return_value=VERIFIED_REGISTRATIONS,
            ),
            patch("builtins.print"),
        ):
            result = kafka_producer.main()

        self.assertEqual(result, 0)
        self.assertEqual(producer.send.call_count, 2)
        first_event = producer.send.call_args_list[0].kwargs["value"]
        second_event = producer.send.call_args_list[1].kwargs["value"]
        self.assertIs(first_event, second_event)
        self.assertEqual(first_event["event_id"], second_event["event_id"])
        self.assertEqual(first_event["source"], "simulation")
        sleep_mock.assert_called_once_with(
            kafka_producer.SEND_RETRY_DELAY_SECONDS
        )
        producer.close.assert_called_once_with(timeout=10)


if __name__ == "__main__":
    unittest.main()
