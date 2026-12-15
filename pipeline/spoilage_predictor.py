"""Assess sensor readings against registered operating limits."""

import math
from decimal import Decimal

from iot_simulator.config import (
    NORMAL_HUMIDITY_RANGE,
    NORMAL_TEMPERATURE_RANGE,
    NORMAL_VIBRATION_RANGE,
)
from pipeline.data_validator import validate_sensor_reading


def _thresholds_for_limits(limits):
    if limits is None:
        return (
            ("temperature", *NORMAL_TEMPERATURE_RANGE),
            ("humidity", *NORMAL_HUMIDITY_RANGE),
            ("vibration", *NORMAL_VIBRATION_RANGE),
        )

    required_limits = (
        "min_temp_c",
        "max_temp_c",
        "max_humidity_pct",
        "max_vibration_g",
    )
    if not isinstance(limits, dict) or any(
        name not in limits for name in required_limits
    ):
        raise ValueError("Container limits are incomplete.")
    values = [limits[name] for name in required_limits]
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float, Decimal))
        or not math.isfinite(value)
        for value in values
    ):
        raise ValueError("Container limits must be finite numbers.")
    minimum, maximum, max_humidity, max_vibration = map(float, values)
    if (
        minimum > maximum
        or not 0 < max_humidity <= 100
        or max_vibration < 0
    ):
        raise ValueError("Container limits are outside supported ranges.")
    return (
        ("temperature", minimum, maximum),
        ("humidity", 0.0, max_humidity),
        ("vibration", 0.0, max_vibration),
    )


def assess_spoilage_risk(reading, limits=None):
    """Assess one reading against registered limits or simulator baselines.

    Risk levels count out-of-limit dimensions; they are operational indicators,
    not food-specific spoilage thresholds or a validated prediction.
    """
    validation_result = validate_sensor_reading(reading)
    container_id = reading.get("container_id") if isinstance(reading, dict) else None

    if not validation_result["is_valid"]:
        return {
            "container_id": container_id,
            "status": "INVALID",
            "deviation_count": 0,
            "risk_level": "UNKNOWN",
            "reasons": validation_result["errors"],
        }

    thresholds = _thresholds_for_limits(limits)

    reasons = []
    for parameter, minimum, maximum in thresholds:
        value = reading[parameter]
        if value < minimum or value > maximum:
            reasons.append(
                f"{parameter} {value} is outside the configured operating range "
                f"[{minimum}, {maximum}]."
            )

    deviation_count = len(reasons)
    return {
        "container_id": container_id,
        "timestamp": reading["timestamp"],
        "status": "WARNING" if deviation_count else "NORMAL",
        "risk_level": (
            "HIGH" if deviation_count >= 2
            else "ELEVATED" if deviation_count == 1
            else "NORMAL"
        ),
        "deviation_count": deviation_count,
        "reasons": reasons,
    }


def summarize_spoilage_observations(readings, limits):
    """Summarize sampled threshold excursions without inferring exposure time."""
    if not isinstance(readings, (list, tuple)):
        raise ValueError("readings must be a list or tuple.")

    thresholds = _thresholds_for_limits(limits)
    valid_observations = 0
    invalid_observations = 0
    observations_with_excursions = 0
    excursions_by_sensor = {name: 0 for name, _, _ in thresholds}

    for reading in readings:
        assessment = assess_spoilage_risk(reading, limits)
        if assessment["status"] == "INVALID":
            invalid_observations += 1
            continue

        valid_observations += 1
        deviating_sensors = [
            name
            for name, lower, upper in thresholds
            if reading[name] < lower or reading[name] > upper
        ]
        if deviating_sensors:
            observations_with_excursions += 1
            for name in deviating_sensors:
                excursions_by_sensor[name] += 1

    excursion_percentage = (
        round(observations_with_excursions / valid_observations * 100, 2)
        if valid_observations
        else None
    )
    return {
        "observations": len(readings),
        "valid_observations": valid_observations,
        "invalid_observations": invalid_observations,
        "observations_with_excursions": observations_with_excursions,
        "excursion_observation_percentage": excursion_percentage,
        "excursions_by_sensor": excursions_by_sensor,
    }
