"""Tests for dashboard metrics derived from sensor data-quality reports."""

import pytest

from pipeline.data_quality_metrics import build_quality_metrics


def test_build_quality_metrics_from_normal_report():
    report = {
        "total_readings": 4,
        "valid_readings": 2,
        "invalid_readings": 2,
        "duplicate_readings": 1,
        "validation_errors": [
            {"reading_index": 1, "errors": ["temperature must be numeric."]},
            {
                "reading_index": 3,
                "errors": ["humidity is required.", "vibration is required."],
            },
        ],
    }

    assert build_quality_metrics(report) == {
        "total_readings": 4,
        "valid_readings": 2,
        "invalid_readings": 2,
        "duplicate_readings": 1,
        "total_validation_errors": 3,
        "validity_percentage": 50.0,
    }


def test_build_quality_metrics_for_zero_readings():
    report = {
        "total_readings": 0,
        "valid_readings": 0,
        "invalid_readings": 0,
        "duplicate_readings": 0,
        "validation_errors": [],
    }

    assert build_quality_metrics(report) == {
        "total_readings": 0,
        "valid_readings": 0,
        "invalid_readings": 0,
        "duplicate_readings": 0,
        "total_validation_errors": 0,
        "validity_percentage": 0.0,
    }


@pytest.mark.parametrize(
    "report, message",
    [
        (None, "report must be a data-quality report dictionary"),
        ({}, "report is missing required fields"),
        (
            {
                "total_readings": -1,
                "valid_readings": 0,
                "invalid_readings": 0,
                "duplicate_readings": 0,
                "validation_errors": [],
            },
            "total_readings must be a non-negative integer",
        ),
        (
            {
                "total_readings": 1,
                "valid_readings": 1,
                "invalid_readings": 0,
                "duplicate_readings": 0,
                "validation_errors": [{"errors": ["unexpected error"]}],
            },
            "one entry per invalid reading",
        ),
        (
            {
                "total_readings": 1,
                "valid_readings": 0,
                "invalid_readings": 1,
                "duplicate_readings": 0,
                "validation_errors": [{"reading_index": 0, "errors": []}],
            },
            "at least one",
        ),
    ],
)
def test_build_quality_metrics_rejects_invalid_report(report, message):
    with pytest.raises(ValueError, match=message):
        build_quality_metrics(report)


def test_validity_percentage_is_rounded_to_two_decimal_places():
    report = {
        "total_readings": 3,
        "valid_readings": 2,
        "invalid_readings": 1,
        "duplicate_readings": 0,
        "validation_errors": [{"reading_index": 2, "errors": ["invalid"]}],
    }

    metrics = build_quality_metrics(report)

    assert metrics["validity_percentage"] == 66.67
    assert isinstance(metrics["total_validation_errors"], int)
