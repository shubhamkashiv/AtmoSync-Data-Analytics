"""Leakage-aware training pipeline for explicitly labelled shipment outcomes."""

import csv
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


FEATURE_COLUMNS = (
    "temperature_mean",
    "temperature_min",
    "temperature_max",
    "temperature_std",
    "humidity_mean",
    "humidity_min",
    "humidity_max",
    "humidity_std",
    "vibration_mean",
    "vibration_min",
    "vibration_max",
    "vibration_std",
    "sensor_reading_count",
)
REQUIRED_COLUMNS = (
    "shipment_id",
    "timestamp",
    "prediction_cutoff",
    "prediction_lead_hours",
    "temperature",
    "humidity",
    "vibration",
    "spoilage_outcome",
    "outcome_at",
)


class SpoilageTrainingDataError(ValueError):
    """Raised when labelled shipment data is missing or unsafe to evaluate."""


def _parse_aware_timestamp(value, field, row_number):
    if not isinstance(value, str) or not value.strip():
        raise SpoilageTrainingDataError(
            "Row {} requires {}.".format(row_number, field)
        )
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as error:
        raise SpoilageTrainingDataError(
            "Row {} has an invalid {} timestamp.".format(row_number, field)
        ) from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise SpoilageTrainingDataError(
            "Row {} {} must include a timezone.".format(row_number, field)
        )
    return parsed.astimezone(timezone.utc)


def load_labeled_sensor_csv(path):
    """Load sensor rows with shipment labels and known outcome timestamps."""
    try:
        handle = Path(path).open("r", encoding="utf-8-sig", newline="")
    except OSError as error:
        raise SpoilageTrainingDataError(
            "Unable to read the labelled sensor CSV."
        ) from error

    with handle:
        reader = csv.DictReader(handle)
        missing = set(REQUIRED_COLUMNS).difference(reader.fieldnames or ())
        if missing:
            raise SpoilageTrainingDataError(
                "Labelled sensor CSV is missing required columns: "
                + ", ".join(sorted(missing))
                + "."
            )
        records = []
        for row_number, row in enumerate(reader, start=2):
            shipment_id = (row.get("shipment_id") or "").strip()
            if not shipment_id:
                raise SpoilageTrainingDataError(
                    "Row {} requires shipment_id.".format(row_number)
                )
            try:
                label_value = int(row["spoilage_outcome"].strip())
            except (TypeError, ValueError, AttributeError) as error:
                raise SpoilageTrainingDataError(
                    "Row {} spoilage_outcome must be 0 or 1.".format(
                        row_number
                    )
                ) from error
            if label_value not in (0, 1):
                raise SpoilageTrainingDataError(
                    "Row {} spoilage_outcome must be 0 or 1.".format(
                        row_number
                    )
                )

            record = {
                "shipment_id": shipment_id,
                "timestamp": _parse_aware_timestamp(
                    row.get("timestamp"), "timestamp", row_number
                ),
                "prediction_cutoff": _parse_aware_timestamp(
                    row.get("prediction_cutoff"),
                    "prediction_cutoff",
                    row_number,
                ),
                "outcome_at": _parse_aware_timestamp(
                    row.get("outcome_at"), "outcome_at", row_number
                ),
                "spoilage_outcome": label_value,
            }
            try:
                lead_hours = float(row["prediction_lead_hours"])
            except (TypeError, ValueError, KeyError) as error:
                raise SpoilageTrainingDataError(
                    "Row {} prediction_lead_hours must be finite and "
                    "positive.".format(row_number)
                ) from error
            actual_lead_hours = (
                record["outcome_at"] - record["prediction_cutoff"]
            ).total_seconds() / 3600
            if (
                not math.isfinite(lead_hours)
                or lead_hours <= 0
                or not math.isclose(
                    lead_hours,
                    actual_lead_hours,
                    rel_tol=0,
                    abs_tol=1e-6,
                )
            ):
                raise SpoilageTrainingDataError(
                    "Row {} prediction_lead_hours must match the positive "
                    "time from prediction_cutoff to outcome_at.".format(
                        row_number
                    )
                )
            record["prediction_lead_hours"] = lead_hours
            if record["timestamp"] >= record["outcome_at"]:
                raise SpoilageTrainingDataError(
                    "Row {} sensor timestamp must precede outcome_at.".format(
                        row_number
                    )
                )
            if record["prediction_cutoff"] >= record["outcome_at"]:
                raise SpoilageTrainingDataError(
                    "Row {} prediction_cutoff must precede outcome_at.".format(
                        row_number
                    )
                )
            for name in ("temperature", "humidity", "vibration"):
                try:
                    value = float(row[name])
                except (TypeError, ValueError, KeyError) as error:
                    raise SpoilageTrainingDataError(
                        "Row {} {} must be a finite number.".format(
                            row_number, name
                        )
                    ) from error
                if not math.isfinite(value):
                    raise SpoilageTrainingDataError(
                        "Row {} {} must be a finite number.".format(
                            row_number, name
                        )
                    )
                record[name] = value
            records.append(record)

    if not records:
        raise SpoilageTrainingDataError(
            "Labelled sensor CSV contains no observations."
        )
    return records


def build_shipment_features(records):
    """Aggregate readings available at each shipment's prediction cutoff."""
    if not isinstance(records, (list, tuple)) or not records:
        raise SpoilageTrainingDataError(
            "records must contain labelled sensor observations."
        )
    by_shipment = defaultdict(list)
    for record in records:
        shipment_id = record.get("shipment_id")
        if not isinstance(shipment_id, str) or not shipment_id.strip():
            raise SpoilageTrainingDataError(
                "Every observation requires a shipment_id."
            )
        by_shipment[shipment_id].append(record)

    examples = []
    for shipment_id, shipment_records in by_shipment.items():
        labels = {row.get("spoilage_outcome") for row in shipment_records}
        outcomes = {row.get("outcome_at") for row in shipment_records}
        prediction_cutoffs = {
            row.get("prediction_cutoff") for row in shipment_records
        }
        prediction_leads = {
            row.get("prediction_lead_hours") for row in shipment_records
        }
        label = next(iter(labels)) if len(labels) == 1 else None
        if (
            isinstance(label, bool)
            or not isinstance(label, int)
            or label not in (0, 1)
        ):
            raise SpoilageTrainingDataError(
                "Shipment {} has missing or inconsistent outcomes.".format(
                    shipment_id
                )
            )
        outcome_at = next(iter(outcomes)) if len(outcomes) == 1 else None
        prediction_cutoff = (
            next(iter(prediction_cutoffs))
            if len(prediction_cutoffs) == 1
            else None
        )
        prediction_lead_hours = (
            next(iter(prediction_leads)) if len(prediction_leads) == 1 else None
        )
        if (
            not isinstance(outcome_at, datetime)
            or outcome_at.tzinfo is None
            or outcome_at.utcoffset() is None
            or not isinstance(prediction_cutoff, datetime)
            or prediction_cutoff.tzinfo is None
            or prediction_cutoff.utcoffset() is None
            or prediction_cutoff >= outcome_at
            or isinstance(prediction_lead_hours, bool)
            or not isinstance(prediction_lead_hours, (int, float))
            or not math.isfinite(prediction_lead_hours)
            or prediction_lead_hours <= 0
            or not math.isclose(
                prediction_lead_hours,
                (outcome_at - prediction_cutoff).total_seconds() / 3600,
                rel_tol=0,
                abs_tol=1e-6,
            )
        ):
            raise SpoilageTrainingDataError(
                "Shipment {} has inconsistent prediction or outcome times."
                .format(shipment_id)
            )
        available_readings = []
        for row in shipment_records:
            timestamp = row.get("timestamp")
            if (
                not isinstance(timestamp, datetime)
                or timestamp.tzinfo is None
                or timestamp.utcoffset() is None
                or timestamp >= outcome_at
            ):
                raise SpoilageTrainingDataError(
                    "Shipment {} contains an invalid or post-outcome "
                    "sensor timestamp.".format(shipment_id)
                )
            if timestamp <= prediction_cutoff:
                available_readings.append(row)
        if not available_readings:
            raise SpoilageTrainingDataError(
                "Shipment {} has no readings at or before prediction_cutoff."
                .format(shipment_id)
            )

        features = {}
        for sensor in ("temperature", "humidity", "vibration"):
            values = [row.get(sensor) for row in available_readings]
            if any(
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                for value in values
            ):
                raise SpoilageTrainingDataError(
                    "Shipment {} has invalid {} values.".format(
                        shipment_id, sensor
                    )
                )
            mean = sum(values) / len(values)
            features[sensor + "_mean"] = mean
            features[sensor + "_min"] = min(values)
            features[sensor + "_max"] = max(values)
            features[sensor + "_std"] = math.sqrt(
                sum((value - mean) ** 2 for value in values) / len(values)
            )
        features["sensor_reading_count"] = len(available_readings)
        examples.append(
            {
                "shipment_id": shipment_id,
                "prediction_cutoff": prediction_cutoff,
                "prediction_lead_hours": prediction_lead_hours,
                "outcome_at": outcome_at,
                "label": label,
                "features": features,
            }
        )
    return sorted(
        examples,
        key=lambda item: (item["prediction_cutoff"], item["shipment_id"]),
    )


def train_and_evaluate(records, *, test_fraction=0.25, random_state=42):
    """Fit a random-forest baseline with a strict chronological holdout."""
    if (
        isinstance(test_fraction, bool)
        or not isinstance(test_fraction, (int, float))
        or not math.isfinite(test_fraction)
        or not 0 < test_fraction < 1
    ):
        raise SpoilageTrainingDataError(
            "test_fraction must be a finite value between 0 and 1."
        )
    examples = build_shipment_features(records)
    prediction_cutoffs = sorted(
        {item["prediction_cutoff"] for item in examples}
    )
    split_index = int(len(prediction_cutoffs) * (1 - test_fraction))
    if split_index < 1 or split_index >= len(prediction_cutoffs):
        raise SpoilageTrainingDataError(
            "At least two distinct prediction cutoffs are required for "
            "chronological validation."
        )
    cutoff = prediction_cutoffs[split_index]
    training = [item for item in examples if item["outcome_at"] < cutoff]
    testing = [
        item for item in examples if item["prediction_cutoff"] >= cutoff
    ]
    if (
        not training
        or not testing
        or len({item["label"] for item in training}) != 2
        or len({item["label"] for item in testing}) != 2
    ):
        raise SpoilageTrainingDataError(
            "The chronological split must contain both outcome classes in "
            "training and validation; provide more labelled shipments."
        )

    try:
        from sklearn.ensemble import RandomForestClassifier
        from sklearn.metrics import (
            average_precision_score,
            accuracy_score,
            balanced_accuracy_score,
            brier_score_loss,
            confusion_matrix,
            f1_score,
            precision_score,
            recall_score,
            roc_auc_score,
        )
        from sklearn.dummy import DummyClassifier
    except ImportError as error:
        raise RuntimeError(
            "Install the development dependencies to train the optional "
            "spoilage model."
        ) from error

    model = RandomForestClassifier(
        n_estimators=200,
        class_weight="balanced",
        random_state=random_state,
    )
    model.fit(
        [[item["features"][name] for name in FEATURE_COLUMNS] for item in training],
        [item["label"] for item in training],
    )
    actual = [item["label"] for item in testing]
    predicted = model.predict(
        [[item["features"][name] for name in FEATURE_COLUMNS] for item in testing]
    )
    probabilities = model.predict_proba(
        [[item["features"][name] for name in FEATURE_COLUMNS] for item in testing]
    )[:, list(model.classes_).index(1)]
    majority_baseline = DummyClassifier(
        strategy="most_frequent"
    ).fit(
        [[item["features"][name] for name in FEATURE_COLUMNS] for item in training],
        [item["label"] for item in training],
    )
    baseline_predictions = majority_baseline.predict(
        [[item["features"][name] for name in FEATURE_COLUMNS] for item in testing]
    )
    return {
        "model": model,
        "metrics": {
            "accuracy": float(accuracy_score(actual, predicted)),
            "balanced_accuracy": float(balanced_accuracy_score(actual, predicted)),
            "precision": float(precision_score(actual, predicted, zero_division=0)),
            "recall": float(recall_score(actual, predicted, zero_division=0)),
            "f1": float(f1_score(actual, predicted, zero_division=0)),
            "roc_auc": float(roc_auc_score(actual, probabilities)),
            "average_precision": float(
                average_precision_score(actual, probabilities)
            ),
            "brier_score": float(brier_score_loss(actual, probabilities)),
            "confusion_matrix": confusion_matrix(
                actual, predicted, labels=[0, 1]
            ).tolist(),
        },
        "validation": {
            "method": (
                "chronological holdout by prediction cutoff with "
                "outcome-matured training labels"
            ),
            "cutoff_utc": cutoff.isoformat(),
            "training_latest_outcome_at_utc": max(
                item["outcome_at"] for item in training
            ).isoformat(),
            "validation_earliest_prediction_cutoff_utc": min(
                item["prediction_cutoff"] for item in testing
            ).isoformat(),
            "training_shipments": len(training),
            "validation_shipments": len(testing),
            "embargoed_shipments": (
                len(examples) - len(training) - len(testing)
            ),
            "training_positive_prevalence": sum(
                item["label"] for item in training
            )
            / len(training),
            "validation_positive_prevalence": sum(actual) / len(actual),
            "majority_baseline_accuracy": float(
                accuracy_score(actual, baseline_predictions)
            ),
            "majority_baseline_balanced_accuracy": float(
                balanced_accuracy_score(actual, baseline_predictions)
            ),
            "feature_columns": list(FEATURE_COLUMNS),
        },
    }


def main(argv=None):
    """Run the optional labelled-data trainer from the command line."""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", help="CSV matching REQUIRED_COLUMNS")
    parser.add_argument("--test-fraction", type=float, default=0.25)
    args = parser.parse_args(argv)
    try:
        result = train_and_evaluate(
            load_labeled_sensor_csv(args.csv_path),
            test_fraction=args.test_fraction,
        )
    except (OSError, SpoilageTrainingDataError, RuntimeError) as error:
        print("Unable to train spoilage model: {}".format(error), file=sys.stderr)
        return 1
    print("Validation:", result["validation"])
    print("Metrics:", result["metrics"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
