from __future__ import annotations

import csv
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from prepare_kaggle_context import (  # noqa: E402
    kelvin_to_celsius,
    prepare_avocado,
    prepare_weather,
)


class KaggleContextTests(unittest.TestCase):
    def test_converts_openweathermap_kelvin_to_celsius(self) -> None:
        self.assertEqual(kelvin_to_celsius(300.0), 26.85)
        self.assertIsNone(kelvin_to_celsius(None))

    def test_aggregates_hourly_weather_to_city_day_in_celsius(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive_path = root / "weather.zip"
            output_path = root / "weather.csv"
            contents = {
                "city_attributes.csv": "City,Country,Latitude,Longitude\nTest City,US,1,2\n",
                "temperature.csv": "datetime,Test City\n2015-01-01 00:00:00,273.15\n2015-01-01 01:00:00,293.15\n",
                "humidity.csv": "datetime,Test City\n2015-01-01 00:00:00,50\n2015-01-01 01:00:00,\n",
                "pressure.csv": "datetime,Test City\n2015-01-01 00:00:00,1000\n2015-01-01 01:00:00,1020\n",
                "wind_speed.csv": "datetime,Test City\n2015-01-01 00:00:00,1\n2015-01-01 01:00:00,3\n",
            }
            with zipfile.ZipFile(archive_path, "w") as archive:
                for name, contents_text in contents.items():
                    archive.writestr(name, contents_text)

            profile = prepare_weather(archive_path, output_path)
            with output_path.open(encoding="utf-8", newline="") as prepared:
                row = next(csv.DictReader(prepared))

        self.assertEqual(profile["hourly_rows"], 2)
        self.assertEqual(profile["daily_city_rows"], 1)
        self.assertEqual(row["AVG_TEMP_C"], "10.0")
        self.assertEqual(row["MIN_TEMP_C"], "0.0")
        self.assertEqual(row["MAX_TEMP_C"], "20.0")
        self.assertEqual(row["AVG_HUMIDITY_PCT"], "50.0")

    def test_normalizes_avocado_price_units_and_keys(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive_path = root / "avocado.zip"
            output_path = root / "avocado.csv"
            contents = (
                ",Date,AveragePrice,Total Volume,4046,4225,4770,Total Bags,Small Bags,Large Bags,XLarge Bags,type,year,region\n"
                "0,01/04/15,1.50,10,1,2,3,4,1,2,1,conventional,2015,Albany\n"
            )
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("avocado.csv", contents)

            profile = prepare_avocado(archive_path, output_path)
            with output_path.open(encoding="utf-8", newline="") as prepared:
                row = next(csv.DictReader(prepared))

        self.assertEqual(profile["rows"], 1)
        self.assertEqual(row["OBSERVATION_DATE"], "2015-01-04")
        self.assertEqual(row["AVG_PRICE_USD_PER_AVOCADO"], "1.5")
        self.assertEqual(row["PRODUCT_TYPE"], "CONVENTIONAL")
        self.assertEqual(row["REGION"], "Albany")


if __name__ == "__main__":
    unittest.main()
