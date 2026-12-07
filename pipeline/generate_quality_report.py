"""Generate a sensor data-quality report from the existing IoT simulator."""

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


def generate_sensor_readings(
    container_ids=CONTAINER_IDS,
    readings_per_container=READINGS_PER_CONTAINER,
):
    """Generate readings with the existing simulated sensor implementation."""
    sensor_states = {
        container_id: create_sensor_state() for container_id in container_ids
    }
    readings = []

    for _ in range(readings_per_container):
        for container_id in container_ids:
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
        readings = generate_sensor_readings()
    elif not isinstance(readings, (list, tuple)):
        raise TypeError("readings must be a list or tuple.")

    summary = check_data_quality(readings)
    build_quality_metrics(summary)
    return export_quality_report(summary, output_path)


def main() -> int:
    try:
        output_path = generate_quality_report()
    except (TypeError, ValueError, QualityReportExportError) as error:
        print(f"Unable to generate the sensor quality report: {error}", file=sys.stderr)
        return 1

    print(f"Saved sensor quality report to: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
