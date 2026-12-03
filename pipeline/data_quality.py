"""Batch data-quality checks for IoT sensor readings."""

from pipeline.data_validator import validate_sensor_reading


def check_data_quality(readings):
    """Validate readings and summarize invalid and duplicate records.

    Duplicate records are identified by their non-empty ``container_id`` and
    ``timestamp`` pair. A repeated record is counted as invalid.
    """
    total_readings = 0
    valid_readings = 0
    duplicate_readings = 0
    seen_readings = set()
    validation_errors = []

    for index, reading in enumerate(readings):
        total_readings += 1
        errors = validate_sensor_reading(reading)["errors"].copy()

        if isinstance(reading, dict):
            container_id = reading.get("container_id")
            timestamp = reading.get("timestamp")
            if (
                isinstance(container_id, str)
                and container_id.strip()
                and isinstance(timestamp, str)
                and timestamp.strip()
            ):
                key = (container_id, timestamp)
                if key in seen_readings:
                    duplicate_readings += 1
                    errors.append(
                        "Duplicate reading based on container_id and timestamp."
                    )
                else:
                    seen_readings.add(key)

        if errors:
            validation_errors.append(
                {"reading_index": index, "errors": errors}
            )
        else:
            valid_readings += 1

    return {
        "total_readings": total_readings,
        "valid_readings": valid_readings,
        "invalid_readings": total_readings - valid_readings,
        "duplicate_readings": duplicate_readings,
        "validation_errors": validation_errors,
    }
