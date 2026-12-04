"""Tests for exporting sensor data-quality reports."""

import json
from datetime import datetime

import pytest

from pipeline.data_quality import check_data_quality
from pipeline.data_quality_report import (
    QualityReportExportError,
    export_quality_report,
)


def test_export_quality_report_writes_formatted_json(tmp_path):
    readings = [
        {
            "container_id": "CONTAINER-001",
            "timestamp": "2026-11-23T21:32:27.431",
            "temperature": 4.82,
            "humidity": 72.16,
            "vibration": 0.21,
        }
    ]
    summary = check_data_quality(readings)
    output_path = tmp_path / "quality-report.json"

    result = export_quality_report(summary, output_path)

    content = output_path.read_text(encoding="utf-8")
    report = json.loads(content)
    assert result == output_path
    assert report["summary"] == summary
    generated_at = datetime.fromisoformat(report["generated_at"])
    assert generated_at.utcoffset() is not None
    assert "\n  " in content


def test_export_quality_report_creates_output_directory(tmp_path):
    output_path = tmp_path / "reports" / "daily" / "quality-report.json"

    export_quality_report({"total_readings": 0}, output_path)

    assert output_path.is_file()
    assert json.loads(output_path.read_text(encoding="utf-8"))["summary"] == {
        "total_readings": 0
    }


def test_export_quality_report_raises_sanitized_error_on_write_failure(tmp_path):
    output_path = tmp_path / "quality-report.json"
    output_path.mkdir()

    with pytest.raises(
        QualityReportExportError,
        match="Unable to write the data-quality report.",
    ) as error:
        export_quality_report({}, output_path)

    assert str(output_path) not in str(error.value)
