import json

from pipeline.generate_quality_report import generate_quality_report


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
