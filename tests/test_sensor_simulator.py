"""Tests for sensor simulator timestamp and reading behavior."""

from datetime import datetime, timedelta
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
    assert sensor_state == {
        name: reading[name]
        for name in ("temperature", "humidity", "vibration")
    }
    assert NORMAL_TEMPERATURE_RANGE[0] <= reading["temperature"] <= NORMAL_TEMPERATURE_RANGE[1]
    assert NORMAL_HUMIDITY_RANGE[0] <= reading["humidity"] <= NORMAL_HUMIDITY_RANGE[1]
    assert NORMAL_VIBRATION_RANGE[0] <= reading["vibration"] <= NORMAL_VIBRATION_RANGE[1]
    assert set(initial_state) == {"temperature", "humidity", "vibration"}
