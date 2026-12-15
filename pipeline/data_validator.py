"""Validation helpers for IoT sensor readings."""

import math
from datetime import datetime, timedelta
from uuid import UUID


REQUIRED_FIELDS = (
    "container_id",
    "timestamp",
    "temperature",
    "humidity",
    "vibration",
)
EVENT_REQUIRED_FIELDS = ("event_id", "product", "source")
VALID_EVENT_SOURCES = ("device", "simulation", "manual")


def validate_sensor_reading(reading):
    """Validate a sensor reading and return its validity and any errors."""
    errors = []

    if not isinstance(reading, dict):
        return {
            "is_valid": False,
            "errors": ["Reading must be a dictionary."],
        }

    for field in REQUIRED_FIELDS:
        if field not in reading:
            errors.append(f"{field} is required.")
        elif reading[field] is None or (
            isinstance(reading[field], str) and not reading[field].strip()
        ):
            errors.append(f"{field} must not be empty.")

    container_id = reading.get("container_id")
    if container_id is not None and not isinstance(container_id, str):
        errors.append("container_id must be a non-empty string.")

    timestamp = reading.get("timestamp")
    if timestamp is not None and not (
        isinstance(timestamp, str) and not timestamp.strip()
    ):
        if not isinstance(timestamp, str):
            errors.append("timestamp must be a valid ISO 8601 datetime string.")
        else:
            try:
                if "T" not in timestamp.upper() and " " not in timestamp:
                    raise ValueError
                datetime.fromisoformat(timestamp)
            except ValueError:
                errors.append(
                    "timestamp must be a valid ISO 8601 datetime string."
                )

    limits = {
        "temperature": (-50, 100, "\u00b0C"),
        "humidity": (0, 100, "%"),
        "vibration": (0, None, ""),
    }
    for field, (minimum, maximum, unit) in limits.items():
        value = reading.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors.append(f"{field} must be numeric.")
            continue
        if isinstance(value, float) and not math.isfinite(value):
            errors.append(f"{field} must be a finite number.")
            continue
        if value < minimum or (maximum is not None and value > maximum):
            if maximum is None:
                errors.append(f"{field} must be non-negative.")
            else:
                errors.append(
                    f"{field} must be between {minimum} and {maximum}{unit}."
                )

    return {"is_valid": not errors, "errors": errors}


def validate_sensor_event(event):
    """Validate a sensor reading plus the canonical Kafka event fields."""
    validation = validate_sensor_reading(event)
    errors = validation["errors"].copy()

    if not isinstance(event, dict):
        return {"is_valid": False, "errors": errors}

    for field in EVENT_REQUIRED_FIELDS:
        if field not in event:
            errors.append(f"{field} is required.")
        elif event[field] is None or (
            isinstance(event[field], str) and not event[field].strip()
        ):
            errors.append(f"{field} must not be empty.")

    event_id = event.get("event_id")
    if event_id is not None and not (
        isinstance(event_id, str) and not event_id.strip()
    ):
        try:
            if not isinstance(event_id, str) or str(UUID(event_id)) != event_id.lower():
                raise ValueError
        except (AttributeError, TypeError, ValueError):
            errors.append("event_id must be a UUID string.")

    product = event.get("product")
    if product is not None and not (
        isinstance(product, str) and product.strip()
    ):
        errors.append("product must be a non-empty string.")
    elif isinstance(product, str) and len(product) > 120:
        errors.append("product must be at most 120 characters.")

    source = event.get("source")
    if source is not None and source not in VALID_EVENT_SOURCES:
        errors.append(
            "source must be one of: " + ", ".join(VALID_EVENT_SOURCES) + "."
        )

    location = event.get("location")
    if location is not None:
        if not isinstance(location, str):
            errors.append("location must be a string or null.")
        elif len(location) > 160:
            errors.append("location must be at most 160 characters.")

    timestamp = event.get("timestamp")
    if isinstance(timestamp, str) and timestamp.strip():
        try:
            parsed_timestamp = datetime.fromisoformat(timestamp)
        except ValueError:
            parsed_timestamp = None
        if parsed_timestamp is not None:
            if (
                parsed_timestamp.tzinfo is None
                or parsed_timestamp.utcoffset() is None
            ):
                errors.append("timestamp must include a UTC timezone.")
            elif parsed_timestamp.utcoffset() != timedelta(0):
                errors.append("timestamp must be in UTC.")

    vibration = event.get("vibration")
    if (
        isinstance(vibration, (int, float))
        and not isinstance(vibration, bool)
        and math.isfinite(vibration)
        and vibration > 100
    ):
        errors.append("vibration must be at most 100.")

    return {"is_valid": not errors, "errors": errors}
