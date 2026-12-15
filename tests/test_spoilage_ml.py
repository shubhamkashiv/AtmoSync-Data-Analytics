import csv
from datetime import datetime, timedelta, timezone

import pytest

from pipeline.spoilage_ml import (
    FEATURE_COLUMNS,
    SpoilageTrainingDataError,
    build_shipment_features,
    load_labeled_sensor_csv,
    train_and_evaluate,
)


def _records(shipment_count=12):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    records = []
    for index in range(shipment_count):
        outcome_at = start + timedelta(days=index + 1)
        label = index % 2
        for reading_index in range(2):
            records.append(
                {
                    "shipment_id": "shipment-{}".format(index),
                    "timestamp": outcome_at - timedelta(hours=8 - reading_index),
                    "prediction_cutoff": outcome_at - timedelta(hours=6),
                    "prediction_lead_hours": 6.0,
                    "outcome_at": outcome_at,
                    "temperature": 3 + label * 8 + reading_index,
                    "humidity": 60 + label * 20,
                    "vibration": 0.1 + label * 0.5,
                    "spoilage_outcome": label,
                }
            )
    return records


def test_feature_engineering_aggregates_only_pre_outcome_sensor_rows():
    records = _records(2)
    features = build_shipment_features(records)

    assert len(features) == 2
    assert features[0]["features"]["sensor_reading_count"] == 2
    assert features[0]["features"]["temperature_mean"] == 3.5
    assert tuple(features[0]["features"]) == FEATURE_COLUMNS


def test_post_cutoff_readings_cannot_change_engineered_features():
    records = _records(2)
    original_features = build_shipment_features(records)
    cutoff = records[0]["prediction_cutoff"]
    outcome_at = records[0]["outcome_at"]
    records.append(
        {
            **records[0],
            "timestamp": cutoff + timedelta(hours=1),
            "temperature": 999.0,
            "humidity": 999.0,
            "vibration": 999.0,
        }
    )

    updated_features = build_shipment_features(records)

    assert updated_features == original_features
    assert outcome_at > cutoff


def test_reading_at_cutoff_is_included_and_lead_time_is_explicit():
    records = _records(1)
    cutoff = records[0]["prediction_cutoff"]
    records.append(
        {
            **records[0],
            "timestamp": cutoff,
            "temperature": 9.0,
        }
    )

    example = build_shipment_features(records)[0]

    assert example["prediction_cutoff"] == cutoff
    assert example["prediction_lead_hours"] == 6.0
    assert example["features"]["sensor_reading_count"] == 3


def test_feature_engineering_rejects_post_outcome_readings():
    records = _records(2)
    records[0]["timestamp"] = records[0]["outcome_at"]

    with pytest.raises(SpoilageTrainingDataError, match="post-outcome"):
        build_shipment_features(records)


def test_loader_requires_explicit_outcome_label_and_time(tmp_path):
    path = tmp_path / "unlabelled.csv"
    path.write_text(
        "container_id,timestamp,temperature,humidity,vibration\n",
        encoding="utf-8",
    )

    with pytest.raises(SpoilageTrainingDataError, match="spoilage_outcome"):
        load_labeled_sensor_csv(path)


def test_loader_parses_explicit_labeled_shipment_observation(tmp_path):
    path = tmp_path / "labelled.csv"
    fields = [
        "shipment_id",
        "timestamp",
        "prediction_cutoff",
        "prediction_lead_hours",
        "temperature",
        "humidity",
        "vibration",
        "spoilage_outcome",
        "outcome_at",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow(
            {
                "shipment_id": "shipment-1",
                "timestamp": "2026-01-01T00:00:00Z",
                "prediction_cutoff": "2026-01-01T12:00:00Z",
                "prediction_lead_hours": "12",
                "temperature": "5.5",
                "humidity": "70",
                "vibration": "0.2",
                "spoilage_outcome": "1",
                "outcome_at": "2026-01-02T00:00:00Z",
            }
        )

    record = load_labeled_sensor_csv(path)[0]

    assert record["shipment_id"] == "shipment-1"
    assert record["spoilage_outcome"] == 1
    assert record["temperature"] == 5.5
    assert record["timestamp"].tzinfo is not None
    assert record["prediction_cutoff"].tzinfo is not None
    assert record["outcome_at"].tzinfo is not None
    assert record["prediction_lead_hours"] == 12


def test_training_uses_chronological_holdout_and_returns_metrics():
    result = train_and_evaluate(_records())

    assert result["validation"]["method"] == (
        "chronological holdout by prediction cutoff with "
        "outcome-matured training labels"
    )
    assert result["validation"]["training_shipments"] == 9
    assert result["validation"]["validation_shipments"] == 3
    assert result["validation"]["embargoed_shipments"] == 0
    assert (
        result["validation"]["training_latest_outcome_at_utc"]
        < result["validation"]["cutoff_utc"]
    )
    assert (
        result["validation"]["validation_earliest_prediction_cutoff_utc"]
        >= result["validation"]["cutoff_utc"]
    )
    assert result["validation"]["feature_columns"] == list(FEATURE_COLUMNS)
    assert set(result["metrics"]) == {
        "accuracy",
        "balanced_accuracy",
        "precision",
        "recall",
        "f1",
        "roc_auc",
        "average_precision",
        "brier_score",
        "confusion_matrix",
    }
    assert all(
        0 <= result["metrics"][name] <= 1
        for name in (
            "accuracy",
            "balanced_accuracy",
            "precision",
            "recall",
            "f1",
            "roc_auc",
            "average_precision",
            "brier_score",
        )
    )
    assert len(result["metrics"]["confusion_matrix"]) == 2
    assert result["validation"]["majority_baseline_accuracy"] >= 0


def test_chronological_holdout_embargoes_labels_not_matured_by_cutoff():
    records = _records()
    for record in records:
        cutoff = record["outcome_at"] - timedelta(hours=36)
        record["prediction_cutoff"] = cutoff
        record["prediction_lead_hours"] = 36.0
        record["timestamp"] = cutoff - timedelta(hours=1)

    result = train_and_evaluate(records)

    assert result["validation"]["training_shipments"] == 8
    assert result["validation"]["validation_shipments"] == 3
    assert result["validation"]["embargoed_shipments"] == 1
    assert (
        result["validation"]["training_latest_outcome_at_utc"]
        < result["validation"]["cutoff_utc"]
    )
    assert (
        result["validation"]["validation_earliest_prediction_cutoff_utc"]
        >= result["validation"]["cutoff_utc"]
    )


def test_chronological_split_requires_both_classes_in_each_partition():
    records = _records()
    cutoff = datetime(2026, 1, 10, tzinfo=timezone.utc)
    for record in records:
        if record["outcome_at"] >= cutoff:
            record["spoilage_outcome"] = 0

    with pytest.raises(SpoilageTrainingDataError, match="both outcome classes"):
        train_and_evaluate(records)


def test_loader_rejects_sensor_readings_at_or_after_outcome(tmp_path):
    path = tmp_path / "labelled.csv"
    fields = [
        "shipment_id",
        "timestamp",
        "prediction_cutoff",
        "prediction_lead_hours",
        "temperature",
        "humidity",
        "vibration",
        "spoilage_outcome",
        "outcome_at",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow(
            {
                "shipment_id": "shipment-1",
                "timestamp": "2026-01-02T00:00:00Z",
                "prediction_cutoff": "2026-01-01T12:00:00Z",
                "prediction_lead_hours": "12",
                "temperature": "5",
                "humidity": "70",
                "vibration": "0.2",
                "spoilage_outcome": "1",
                "outcome_at": "2026-01-02T00:00:00Z",
            }
        )

    with pytest.raises(SpoilageTrainingDataError, match="must precede"):
        load_labeled_sensor_csv(path)
