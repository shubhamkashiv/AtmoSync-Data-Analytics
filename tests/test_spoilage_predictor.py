"""Tests for environmental baseline assessment."""

import unittest
from decimal import Decimal

from iot_simulator.config import (
    NORMAL_HUMIDITY_RANGE,
    NORMAL_TEMPERATURE_RANGE,
    NORMAL_VIBRATION_RANGE,
)
from pipeline.spoilage_predictor import (
    assess_spoilage_risk,
    summarize_spoilage_observations,
)


class AssessSpoilageRiskTests(unittest.TestCase):
    def setUp(self):
        self.valid_reading = {
            "container_id": "CONTAINER-001",
            "timestamp": "2026-11-23T21:32:27.431",
            "temperature": 4.82,
            "humidity": 72.16,
            "vibration": 0.21,
        }

    def test_all_parameters_within_baselines_are_normal(self):
        result = assess_spoilage_risk(self.valid_reading)

        self.assertEqual(result["status"], "NORMAL")
        self.assertEqual(result["risk_level"], "NORMAL")
        self.assertEqual(result["deviation_count"], 0)
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["container_id"], self.valid_reading["container_id"])
        self.assertEqual(result["timestamp"], self.valid_reading["timestamp"])

    def test_temperature_outside_baseline_is_warning(self):
        reading = self.valid_reading.copy()
        reading["temperature"] = NORMAL_TEMPERATURE_RANGE[1] + 1

        result = assess_spoilage_risk(reading)

        self.assertEqual(result["status"], "WARNING")
        self.assertEqual(result["risk_level"], "ELEVATED")
        self.assertEqual(result["deviation_count"], 1)
        self.assertIn("temperature", result["reasons"][0])

    def test_humidity_outside_baseline_is_warning(self):
        reading = self.valid_reading.copy()
        reading["humidity"] = NORMAL_HUMIDITY_RANGE[0] - 1

        result = assess_spoilage_risk(reading)

        self.assertEqual(result["status"], "WARNING")
        self.assertEqual(result["risk_level"], "ELEVATED")
        self.assertEqual(result["deviation_count"], 1)
        self.assertIn("humidity", result["reasons"][0])

    def test_vibration_outside_baseline_is_warning(self):
        reading = self.valid_reading.copy()
        reading["vibration"] = NORMAL_VIBRATION_RANGE[1] + 0.1

        result = assess_spoilage_risk(reading)

        self.assertEqual(result["status"], "WARNING")
        self.assertEqual(result["risk_level"], "ELEVATED")
        self.assertEqual(result["deviation_count"], 1)
        self.assertIn("vibration", result["reasons"][0])

    def test_multiple_deviations_are_counted(self):
        reading = self.valid_reading.copy()
        reading.update(
            temperature=NORMAL_TEMPERATURE_RANGE[1] + 1,
            humidity=NORMAL_HUMIDITY_RANGE[0] - 1,
            vibration=NORMAL_VIBRATION_RANGE[1] + 0.1,
        )

        result = assess_spoilage_risk(reading)

        self.assertEqual(result["status"], "WARNING")
        self.assertEqual(result["risk_level"], "HIGH")
        self.assertEqual(result["deviation_count"], 3)
        self.assertEqual(len(result["reasons"]), 3)

    def test_registered_container_limits_override_simulator_baselines(self):
        reading = self.valid_reading.copy()
        reading.update(temperature=1.5, humidity=88.0, vibration=0.8)
        limits = {
            "min_temp_c": 0.0,
            "max_temp_c": 10.0,
            "max_humidity_pct": 90.0,
            "max_vibration_g": 1.0,
        }

        result = assess_spoilage_risk(reading, limits)

        self.assertEqual(result["risk_level"], "NORMAL")
        self.assertEqual(result["deviation_count"], 0)

    def test_registered_decimal_limits_are_supported(self):
        limits = {
            "min_temp_c": Decimal("2.000"),
            "max_temp_c": Decimal("8.000"),
            "max_humidity_pct": Decimal("85.000"),
            "max_vibration_g": Decimal("0.5000"),
        }

        result = assess_spoilage_risk(self.valid_reading, limits)

        self.assertEqual(result["risk_level"], "NORMAL")

    def test_registered_limits_detect_multiple_out_of_limit_values(self):
        reading = self.valid_reading.copy()
        reading.update(temperature=9.0, humidity=90.0, vibration=0.7)
        limits = {
            "min_temp_c": 2.0,
            "max_temp_c": 8.0,
            "max_humidity_pct": 85.0,
            "max_vibration_g": 0.5,
        }

        result = assess_spoilage_risk(reading, limits)

        self.assertEqual(result["risk_level"], "HIGH")
        self.assertEqual(result["deviation_count"], 3)

    def test_invalid_registered_limits_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            assess_spoilage_risk(self.valid_reading, {})

    def test_summarize_observations_reports_excursions_not_duration(self):
        readings = [
            self.valid_reading,
            {
                **self.valid_reading,
                "timestamp": "2026-11-23T21:32:28.431",
                "vibration": 0.8,
            },
            {"container_id": "CONTAINER-001"},
        ]
        limits = {
            "min_temp_c": 2.0,
            "max_temp_c": 8.0,
            "max_humidity_pct": 85.0,
            "max_vibration_g": 0.5,
        }

        summary = summarize_spoilage_observations(readings, limits)

        self.assertEqual(summary["observations"], 3)
        self.assertEqual(summary["valid_observations"], 2)
        self.assertEqual(summary["invalid_observations"], 1)
        self.assertEqual(summary["observations_with_excursions"], 1)
        self.assertEqual(summary["excursion_observation_percentage"], 50.0)
        self.assertEqual(
            summary["excursions_by_sensor"],
            {"temperature": 0, "humidity": 0, "vibration": 1},
        )
        self.assertNotIn("duration", summary)

    def test_summarize_observations_has_no_percentage_without_valid_samples(self):
        summary = summarize_spoilage_observations(
            [{"container_id": "CONTAINER-001"}],
            {
                "min_temp_c": 2.0,
                "max_temp_c": 8.0,
                "max_humidity_pct": 85.0,
                "max_vibration_g": 0.5,
            },
        )

        self.assertIsNone(summary["excursion_observation_percentage"])

    def test_invalid_input_returns_validation_errors(self):
        result = assess_spoilage_risk({"container_id": "CONTAINER-001"})

        self.assertEqual(result["status"], "INVALID")
        self.assertEqual(result["risk_level"], "UNKNOWN")
        self.assertEqual(result["container_id"], "CONTAINER-001")
        self.assertEqual(result["deviation_count"], 0)
        self.assertNotIn("timestamp", result)
        self.assertIn("timestamp is required.", result["reasons"])


if __name__ == "__main__":
    unittest.main()
