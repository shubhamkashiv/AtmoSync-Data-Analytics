"""Tests for batch sensor data-quality checks."""

from pipeline.data_quality import check_data_quality


def valid_reading(**updates):
    reading = {
        "container_id": "CONTAINER-001",
        "timestamp": "2026-11-23T21:32:27.431",
        "temperature": 4.82,
        "humidity": 72.16,
        "vibration": 0.21,
    }
    reading.update(updates)
    return reading


def test_valid_readings_are_counted():
    readings = [
        valid_reading(),
        valid_reading(container_id="CONTAINER-002"),
    ]
    result = check_data_quality(readings)

    assert result == {
        "total_readings": 2,
        "valid_readings": 2,
        "invalid_readings": 0,
        "duplicate_readings": 0,
        "validation_errors": [],
    }


def test_invalid_numeric_values_are_reported():
    result = check_data_quality([valid_reading(temperature="warm")])

    assert result["total_readings"] == 1
    assert result["valid_readings"] == 0
    assert result["invalid_readings"] == 1
    assert result["duplicate_readings"] == 0
    assert result["validation_errors"] == [
        {
            "reading_index": 0,
            "errors": ["temperature must be numeric."],
        }
    ]


def test_missing_required_fields_are_reported():
    result = check_data_quality([{"container_id": "CONTAINER-001"}])

    assert result["invalid_readings"] == 1
    errors = result["validation_errors"][0]["errors"]
    assert "timestamp is required." in errors
    assert "temperature is required." in errors
    assert "humidity is required." in errors
    assert "vibration is required." in errors


def test_duplicate_container_and_timestamp_is_invalid():
    reading = valid_reading()
    result = check_data_quality([reading, reading.copy()])

    assert result["total_readings"] == 2
    assert result["valid_readings"] == 1
    assert result["invalid_readings"] == 1
    assert result["duplicate_readings"] == 1
    assert result["validation_errors"] == [
        {
            "reading_index": 1,
            "errors": [
                "Duplicate reading based on container_id and timestamp."
            ],
        }
    ]
