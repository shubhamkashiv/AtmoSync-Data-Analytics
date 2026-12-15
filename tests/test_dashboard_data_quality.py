"""Tests for dashboard quality-report loading."""

import json

import pytest

from dashboard.data_quality import load_quality_metrics


def test_load_quality_metrics_returns_none_when_report_is_missing(tmp_path):
    assert load_quality_metrics(tmp_path / "missing.json") is None


def test_load_quality_metrics_uses_exported_summary(tmp_path):
    report_path = tmp_path / "quality.json"
    report_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-11-23T21:32:27+00:00",
                "summary": {
                    "total_readings": 2,
                    "valid_readings": 1,
                    "invalid_readings": 1,
                    "duplicate_readings": 0,
                    "validation_errors": [
                        {"reading_index": 1, "errors": ["invalid reading"]}
                    ],
                },
            }
        ),
        encoding="utf-8",
    )

    assert load_quality_metrics(report_path) == {
        "total_readings": 2,
        "valid_readings": 1,
        "invalid_readings": 1,
        "duplicate_readings": 0,
        "total_validation_errors": 1,
        "validity_percentage": 50.0,
        "generated_at": "2026-11-23T21:32:27+00:00",
    }


def test_load_quality_metrics_preserves_report_provenance(tmp_path):
    report_path = tmp_path / "quality.json"
    provenance = {
        "source_file": "datasets/processed/simulated_iot_data.csv",
        "data_classification": "simulated sensor snapshot",
        "record_count": 1,
    }
    report_path.write_text(
        json.dumps(
            {
                "summary": {
                    "total_readings": 1,
                    "valid_readings": 1,
                    "invalid_readings": 0,
                    "duplicate_readings": 0,
                    "validation_errors": [],
                },
                "provenance": provenance,
            }
        ),
        encoding="utf-8",
    )

    assert load_quality_metrics(report_path)["provenance"] == provenance


def test_load_quality_metrics_rejects_report_without_summary(tmp_path):
    report_path = tmp_path / "quality.json"
    report_path.write_text(json.dumps({"generated_at": "timestamp"}), encoding="utf-8")

    with pytest.raises(ValueError, match="must contain a summary object"):
        load_quality_metrics(report_path)
