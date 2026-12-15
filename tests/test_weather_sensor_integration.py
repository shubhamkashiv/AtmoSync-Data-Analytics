"""Tests for explicit weather/sensor location and local-date alignment."""

import pandas as pd
import pytest

from pipeline.weather_sensor import align_weather_sensor_observations


def weather_frame(date="2024-03-25", city="Tokyo", timezone="Asia/Tokyo"):
    return pd.DataFrame(
        [{"City": city, "DATE": date, "Timezone": timezone, "TAVG": 12.0}]
    )


def sensor_frame(timestamp="2024-03-24T16:30:00+00:00"):
    return pd.DataFrame(
        [
            {
                "container_id": "DEMO-C-1",
                "timestamp": timestamp,
                "temperature": 4.0,
            }
        ]
    )


def test_alignment_requires_explicit_location_mapping():
    result = align_weather_sensor_observations(
        weather_frame(),
        sensor_frame(),
    )

    assert result["status"] == "missing_location_mapping"
    assert result["matched_rows"] == 0
    assert result["preliminary_utc_calendar_date_overlap"] == 0


def test_timezone_conversion_matches_weather_local_date():
    result = align_weather_sensor_observations(
        weather_frame(),
        sensor_frame(),
        {"DEMO-C-1": "Tokyo"},
    )

    assert result["status"] == "matched"
    assert result["matched_rows"] == 1
    assert result["matches"].iloc[0]["_weather_local_date"].isoformat() == (
        "2024-03-25"
    )
    assert result["matches"].iloc[0]["TAVG"] == 12.0


def test_naive_sensor_timestamps_are_not_assumed_to_be_utc():
    result = align_weather_sensor_observations(
        weather_frame(),
        sensor_frame(timestamp="2024-03-24T16:30:00"),
        {"DEMO-C-1": "Tokyo"},
    )

    assert result["status"] == "no_timezone_aware_sensor_timestamps"
    assert result["valid_sensor_timestamps"] == 0
    assert result["timezone_missing_sensor_timestamps"] == 1
    assert result["invalid_sensor_timestamps"] == 0
    assert result["matched_rows"] == 0


def test_explicit_city_mapping_does_not_match_different_dates():
    result = align_weather_sensor_observations(
        weather_frame(date="2024-03-25"),
        sensor_frame(timestamp="2024-03-25T16:30:00+00:00"),
        {"DEMO-C-1": "Tokyo"},
    )

    assert result["status"] == "no_overlapping_city_dates"
    assert result["location_matches"] == 1
    assert result["matched_rows"] == 0


def test_unmapped_container_and_bad_schema_are_reported():
    result = align_weather_sensor_observations(
        weather_frame(),
        sensor_frame(),
        {"ANOTHER-CONTAINER": "Tokyo"},
    )
    assert result["status"] == "no_location_matches"
    assert result["mapped_sensor_rows"] == 0

    with pytest.raises(ValueError, match="Missing required"):
        align_weather_sensor_observations(pd.DataFrame(), sensor_frame())


def test_ambiguous_timezone_for_one_city_is_rejected():
    weather = pd.concat(
        [
            weather_frame(timezone="Asia/Tokyo"),
            weather_frame(date="2024-03-26", timezone="Asia/Seoul"),
        ],
        ignore_index=True,
    )

    with pytest.raises(ValueError, match="one unambiguous timezone"):
        align_weather_sensor_observations(
            weather,
            sensor_frame(),
            {"DEMO-C-1": "Tokyo"},
        )


def test_duplicate_weather_city_date_rows_are_rejected():
    duplicate_weather = pd.concat(
        [weather_frame(), weather_frame()],
        ignore_index=True,
    )

    with pytest.raises(ValueError, match="one row per city and local date"):
        align_weather_sensor_observations(
            duplicate_weather,
            sensor_frame(),
            {"DEMO-C-1": "Tokyo"},
        )
