import json

from pipeline.data_quality import check_data_quality
from pipeline.generate_quality_report import (
    generate_quality_report,
    generate_sensor_readings,
    load_sensor_snapshot,
)


def controlled_readings():
    return [
        {
            "container_id": "CONTAINER-001",
            "timestamp": "2026-11-23T21:32:27.431",
            "temperature": 4.82,
            "humidity": 72.16,
            "vibration": 0.21,
        },
        {
            "container_id": "CONTAINER-001",
            "timestamp": "2026-11-23T21:32:27.431",
            "temperature": 4.82,
            "humidity": 72.16,
            "vibration": 0.21,
        },
    ]


def test_generate_quality_report_exports_controlled_data(tmp_path):
    output_path = tmp_path / "reports" / "sensor_quality_report.json"

    result = generate_quality_report(controlled_readings(), output_path)

    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert result == output_path
    assert report["summary"] == {
        "total_readings": 2,
        "valid_readings": 1,
        "invalid_readings": 1,
        "duplicate_readings": 1,
        "validation_errors": [
            {
                "reading_index": 1,
                "errors": [
                    "Duplicate reading based on container_id and timestamp."
                ],
            }
        ],
    }


def test_generate_quality_report_rejects_non_batch_readings(tmp_path):
    try:
        generate_quality_report({"container_id": "CONTAINER-001"}, tmp_path / "report.json")
    except TypeError as error:
        assert str(error) == "readings must be a list or tuple."
    else:
        raise AssertionError("Expected TypeError")


def test_simulated_quality_batch_has_unique_timestamps_per_container():
    summary = check_data_quality(generate_sensor_readings())

    assert summary["total_readings"] == 30
    assert summary["duplicate_readings"] == 0


def test_default_quality_report_uses_checked_in_sensor_snapshot(tmp_path):
    readings = load_sensor_snapshot()
    output_path = tmp_path / "sensor_quality_report.json"

    generate_quality_report(output_path=output_path)

    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert len(readings) == 30
    assert report["summary"] == check_data_quality(readings)
    assert report["provenance"] == {
        "source_file": "datasets/processed/simulated_iot_data.csv",
        "data_classification": "simulated sensor snapshot",
        "record_count": 30,
    }


def test_snapshot_loader_rejects_missing_sensor_fields(tmp_path):
    snapshot = tmp_path / "incomplete.csv"
    snapshot.write_text("container_id,timestamp\nC-1,2026-01-01T00:00:00Z\n")

    try:
        load_sensor_snapshot(snapshot)
    except ValueError as error:
        assert "humidity" in str(error)
    else:
        raise AssertionError("Expected incomplete snapshot to be rejected")
