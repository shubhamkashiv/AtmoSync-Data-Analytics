"""Tests for sensor simulator timestamp and reading behavior."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from iot_simulator.config import (
    NORMAL_HUMIDITY_RANGE,
    NORMAL_TEMPERATURE_RANGE,
    NORMAL_VIBRATION_RANGE,
)
from iot_simulator.sensor_simulator import create_sensor_state, generate_reading


def test_generated_reading_uses_aware_utc_timestamp_and_preserves_normal_values():
    sensor_state = create_sensor_state()
    initial_state = sensor_state.copy()

    with patch("iot_simulator.sensor_simulator.random.random", return_value=1.0):
        reading = generate_reading("CONTAINER-001", sensor_state)

    timestamp = datetime.fromisoformat(reading["timestamp"])
    assert timestamp.tzinfo is not None
    assert timestamp.utcoffset() == timedelta(0)
    assert reading["container_id"] == "CONTAINER-001"
    assert {
        name: sensor_state[name]
        for name in ("temperature", "humidity", "vibration")
    } == {
        name: reading[name]
        for name in ("temperature", "humidity", "vibration")
    }
    assert sensor_state["_last_timestamp"] == timestamp
    assert NORMAL_TEMPERATURE_RANGE[0] <= reading["temperature"] <= NORMAL_TEMPERATURE_RANGE[1]
    assert NORMAL_HUMIDITY_RANGE[0] <= reading["humidity"] <= NORMAL_HUMIDITY_RANGE[1]
    assert NORMAL_VIBRATION_RANGE[0] <= reading["vibration"] <= NORMAL_VIBRATION_RANGE[1]
    assert set(initial_state) == {"temperature", "humidity", "vibration"}


def test_generated_timestamps_advance_when_clock_repeats():
    fixed_time = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    sensor_state = create_sensor_state()

    with (
        patch("iot_simulator.sensor_simulator.datetime") as clock,
        patch("iot_simulator.sensor_simulator.random.random", return_value=1.0),
    ):
        clock.now.return_value = fixed_time
        readings = [
            generate_reading("CONTAINER-001", sensor_state)
            for _ in range(3)
        ]

    timestamps = [datetime.fromisoformat(reading["timestamp"]) for reading in readings]
    assert timestamps[1] - timestamps[0] == timedelta(milliseconds=1)
    assert timestamps[2] - timestamps[1] == timedelta(milliseconds=1)
