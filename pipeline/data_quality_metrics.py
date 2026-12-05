"""Build dashboard metrics from a sensor data-quality report."""


def build_quality_metrics(report):
    """Return dashboard-ready metrics from ``check_data_quality`` output.

    Raises ``ValueError`` when the report is missing required fields, has
    malformed values, or contains inconsistent reading counts.
    """
    required_fields = {
        "total_readings",
        "valid_readings",
        "invalid_readings",
        "duplicate_readings",
        "validation_errors",
    }
    if not isinstance(report, dict):
        raise ValueError("report must be a data-quality report dictionary.")

    missing_fields = required_fields - report.keys()
    if missing_fields:
        missing = ", ".join(sorted(missing_fields))
        raise ValueError("report is missing required fields: " + missing)

    counts = {}
    for field in (
        "total_readings",
        "valid_readings",
        "invalid_readings",
        "duplicate_readings",
    ):
        value = report[field]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(field + " must be a non-negative integer.")
        counts[field] = value

    if counts["total_readings"] != (
        counts["valid_readings"] + counts["invalid_readings"]
    ):
        raise ValueError(
            "total_readings must equal valid_readings plus invalid_readings."
        )
    if counts["duplicate_readings"] > counts["invalid_readings"]:
        raise ValueError("duplicate_readings cannot exceed invalid_readings.")

    validation_errors = report["validation_errors"]
    if not isinstance(validation_errors, list):
        raise ValueError("validation_errors must be a list.")
    if len(validation_errors) != counts["invalid_readings"]:
        raise ValueError(
            "validation_errors must contain one entry per invalid reading."
        )

    total_validation_errors = 0
    for index, entry in enumerate(validation_errors):
        if not isinstance(entry, dict) or not isinstance(
            entry.get("errors"), list
        ):
            raise ValueError(
                "validation_errors entries must contain an errors list "
                "(entry {}).".format(index)
            )
        errors = entry["errors"]
        if not errors or any(
            not isinstance(error, str) or not error for error in errors
        ):
            raise ValueError(
                "validation_errors entries must contain at least one "
                "non-empty error string "
                "(entry {}).".format(index)
            )
        total_validation_errors += len(errors)

    total_readings = counts["total_readings"]
    validity_percentage = (
        round(counts["valid_readings"] / total_readings * 100, 2)
        if total_readings
        else 0.0
    )

    return {
        **counts,
        "total_validation_errors": total_validation_errors,
        "validity_percentage": validity_percentage,
    }
