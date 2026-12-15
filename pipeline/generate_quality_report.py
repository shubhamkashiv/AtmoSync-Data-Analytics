"""Generate a sensor data-quality report from the existing IoT simulator."""

import csv
import sys
from pathlib import Path

from iot_simulator.config import CONTAINER_IDS, READINGS_PER_CONTAINER
from iot_simulator.sensor_simulator import create_sensor_state, generate_reading
from pipeline.data_quality import check_data_quality
from pipeline.data_quality_metrics import build_quality_metrics
from pipeline.data_quality_report import (
    QualityReportExportError,
    export_quality_report,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_QUALITY_REPORT = PROJECT_ROOT / "data" / "reports" / "sensor_quality_report.json"
DEFAULT_SENSOR_SNAPSHOT = (
    PROJECT_ROOT / "datasets" / "processed" / "simulated_iot_data.csv"
)
SENSOR_FIELDS = (
    "container_id",
    "timestamp",
    "temperature",
    "humidity",
    "vibration",
)


class QualityReportInputError(ValueError):
    """Raised when the configured sensor snapshot cannot be validated."""


def load_sensor_snapshot(path=DEFAULT_SENSOR_SNAPSHOT):
    """Load the checked-in sensor CSV as numeric readings without simulating."""
    try:
        handle = Path(path).open("r", encoding="utf-8-sig", newline="")
    except OSError as error:
        raise QualityReportInputError(
            "Unable to read the configured sensor snapshot."
        ) from error

    readings = []
    with handle:
        reader = csv.DictReader(handle)
        missing = set(SENSOR_FIELDS).difference(reader.fieldnames or ())
        if missing:
            raise QualityReportInputError(
                "Sensor snapshot is missing required columns: "
                + ", ".join(sorted(missing))
                + "."
            )
        for row in reader:
            reading = {
                "container_id": row["container_id"],
                "timestamp": row["timestamp"],
            }
            for field in ("temperature", "humidity", "vibration"):
                try:
                    reading[field] = float(row[field])
                except (TypeError, ValueError):
                    reading[field] = row[field]
            readings.append(reading)
    if not readings:
        raise QualityReportInputError(
            "Configured sensor snapshot contains no readings."
        )
    return readings


def generate_sensor_readings():
    """Generate readings with the existing simulated sensor implementation."""
    sensor_states = {
        container_id: create_sensor_state() for container_id in CONTAINER_IDS
    }
    readings = []
    for _ in range(READINGS_PER_CONTAINER):
        for container_id in CONTAINER_IDS:
            readings.append(
                generate_reading(container_id, sensor_states[container_id])
            )
    return readings


def generate_quality_report(
    readings=None,
    output_path=DEFAULT_QUALITY_REPORT,
):
    """Validate readings and export a dashboard-ready JSON quality report."""
    if readings is None:
        readings = load_sensor_snapshot()
        provenance = {
            "source_file": "datasets/processed/simulated_iot_data.csv",
            "data_classification": "simulated sensor snapshot",
            "record_count": len(readings),
        }
    elif not isinstance(readings, (list, tuple)):
        raise TypeError("readings must be a list or tuple.")
    else:
        provenance = {
            "source": "caller-provided readings",
            "data_classification": (
                "caller-provided; provenance not independently verified"
            ),
            "record_count": len(readings),
        }

    summary = check_data_quality(readings)
    build_quality_metrics(summary)
    return export_quality_report(summary, output_path, provenance)


def main() -> int:
    try:
        output_path = generate_quality_report()
    except (
        OSError,
        TypeError,
        ValueError,
        QualityReportExportError,
    ) as error:
        print(f"Unable to generate the sensor quality report: {error}", file=sys.stderr)
        return 1

    print(f"Saved sensor quality report to: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
