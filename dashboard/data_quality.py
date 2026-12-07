"""Helpers for loading dashboard-ready sensor data-quality metrics."""

import json
from pathlib import Path

from pipeline.data_quality_metrics import build_quality_metrics


DEFAULT_QUALITY_REPORT = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "reports"
    / "sensor_quality_report.json"
)


def load_quality_metrics(report_path=DEFAULT_QUALITY_REPORT):
    """Load metrics from an exported quality report, or return None if absent."""
    try:
        with Path(report_path).open(encoding="utf-8") as report_file:
            report = json.load(report_file)
    except FileNotFoundError:
        return None

    if not isinstance(report, dict) or not isinstance(
        report.get("summary"), dict
    ):
        raise ValueError("Quality report must contain a summary object.")

    return build_quality_metrics(report["summary"])
