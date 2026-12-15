"""Send simulated sensor readings to the local Kafka broker."""

import sys
import time
from uuid import uuid4

from kafka import KafkaProducer
from kafka.errors import KafkaError
from kafka.serializer import DefaultSerializer, JsonSerializer

from iot_simulator.config import (
    CONTAINER_IDS,
    GENERATION_INTERVAL_SECONDS,
    READINGS_PER_CONTAINER,
)
from iot_simulator.container_metadata import DEMO_CONTAINER_METADATA
from iot_simulator.container_registration import (
    ContainerRegistrationError,
    read_environment,
    verify_demo_containers,
)
from iot_simulator.sensor_simulator import create_sensor_state, generate_reading
from pipeline.data_validator import validate_sensor_event


BROKER = "127.0.0.1:9092"
TOPIC = "sensor.raw"
MAX_SEND_ATTEMPTS = 3
SEND_RETRY_DELAY_SECONDS = 1


def build_sensor_event(reading):
    """Enrich one simulator reading with its canonical event metadata."""
    if not isinstance(reading, dict):
        raise ValueError("Reading must be a dictionary.")

    container_id = reading.get("container_id")
    if not isinstance(container_id, str):
        raise ValueError("Reading has no registered container ID.")
    container_metadata = DEMO_CONTAINER_METADATA.get(container_id)
    if container_metadata is None:
        raise ValueError(
            "No registration metadata for container {!r}.".format(container_id)
        )

    event = reading.copy()
    event.setdefault("event_id", str(uuid4()))
    event["product"] = container_metadata["product"]
    event["source"] = "simulation"
    return event


def _send_sensor_event(producer, event):
    """Retry transient send failures using the same serialized event identity."""
    for attempt in range(MAX_SEND_ATTEMPTS):
        try:
            return producer.send(
                TOPIC,
                key=event["container_id"],
                value=event,
            ).get(timeout=10)
        except KafkaError as error:
            if not error.retriable or attempt == MAX_SEND_ATTEMPTS - 1:
                raise
            time.sleep(SEND_RETRY_DELAY_SECONDS * (2 ** attempt))


def _print_reading_summary(
    total_generated: int,
    valid_sent: int,
    invalid_rejected: int,
) -> None:
    print(
        "Reading summary: "
        f"total generated={total_generated}, "
        f"valid sent={valid_sent}, "
        f"invalid rejected={invalid_rejected}"
    )


def main() -> int:
    try:
        api_base_url, api_key = read_environment()
        registration_results = verify_demo_containers(api_base_url, api_key)
    except ContainerRegistrationError as error:
        print("Container registration check failed: {}".format(error), file=sys.stderr)
        return 1
    unverified = [result for result in registration_results if not result.succeeded]
    if unverified:
        for result in unverified:
            print(
                "Container {} is not verified: {}".format(
                    result.container_id,
                    result.message,
                ),
                file=sys.stderr,
            )
        return 1

    sensor_states = {
        container_id: create_sensor_state() for container_id in CONTAINER_IDS
    }
    total_generated = 0
    valid_sent = 0
    invalid_rejected = 0

    try:
        producer = KafkaProducer(
            bootstrap_servers=BROKER,
            key_serializer=DefaultSerializer(),
            value_serializer=JsonSerializer(),
        )
    except KafkaError as error:
        print(f"Could not connect to Kafka at {BROKER}: {error}", file=sys.stderr)
        _print_reading_summary(total_generated, valid_sent, invalid_rejected)
        return 1

    close_failed = False
    try:
        for reading_number in range(READINGS_PER_CONTAINER):
            for container_id in CONTAINER_IDS:
                reading = generate_reading(
                    container_id,
                    sensor_states[container_id],
                )
                total_generated += 1
                try:
                    event = build_sensor_event(reading)
                except ValueError as error:
                    invalid_rejected += 1
                    print(
                        f"Rejected reading for {container_id}; "
                        f"event error: {error}"
                    )
                    continue

                validation_result = validate_sensor_event(event)
                if not validation_result["is_valid"]:
                    invalid_rejected += 1
                    errors = "; ".join(validation_result["errors"])
                    print(
                        f"Rejected reading for {container_id}; "
                        f"validation errors: {errors}"
                    )
                    continue

                try:
                    kafka_metadata = _send_sensor_event(producer, event)
                except KafkaError as error:
                    print(
                        f"Could not send reading for {container_id}: {error}",
                        file=sys.stderr,
                    )
                    return 1

                valid_sent += 1
                print(
                    f"Sent reading for {container_id} to "
                    f"{kafka_metadata.topic} "
                    f"(partition {kafka_metadata.partition})"
                )

            if reading_number < READINGS_PER_CONTAINER - 1:
                time.sleep(GENERATION_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        print("\nProducer stopped.")
    finally:
        try:
            producer.close(timeout=10)
        except KafkaError as error:
            print(f"Error closing Kafka producer: {error}", file=sys.stderr)
            close_failed = True
        _print_reading_summary(total_generated, valid_sent, invalid_rejected)

    return 1 if close_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
