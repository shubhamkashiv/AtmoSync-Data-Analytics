"""Location- and local-date-aware alignment of weather and sensor snapshots."""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd


def _parse_aware_utc_timestamp(value):
    try:
        timestamp = pd.Timestamp(value)
    except (TypeError, ValueError, OverflowError):
        return pd.NaT, False
    if pd.isna(timestamp):
        return pd.NaT, False
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        return pd.NaT, True
    return timestamp.tz_convert("UTC"), False


def align_weather_sensor_observations(
    weather,
    sensors,
    container_to_city=None,
):
    """Align observations only when an explicit container-to-city map exists.

    Timezone-aware sensor timestamps are converted from UTC to the weather
    location's timezone before calendar-date matching. Naive sensor timestamps
    are excluded rather than assumed to be UTC. The function never guesses a
    location from a container ID, origin, or destination.
    """
    if not isinstance(weather, pd.DataFrame) or not isinstance(
        sensors, pd.DataFrame
    ):
        raise ValueError("weather and sensors must be pandas DataFrames.")

    required_weather = {"City", "DATE", "Timezone"}
    required_sensors = {"container_id", "timestamp"}
    missing_weather = required_weather.difference(weather.columns)
    missing_sensors = required_sensors.difference(sensors.columns)
    if missing_weather or missing_sensors:
        missing = []
        if missing_weather:
            missing.append(
                "weather columns: " + ", ".join(sorted(missing_weather))
            )
        if missing_sensors:
            missing.append(
                "sensor columns: " + ", ".join(sorted(missing_sensors))
            )
        raise ValueError("Missing required " + "; ".join(missing) + ".")

    weather_rows = weather.copy()
    weather_rows["_weather_date"] = pd.to_datetime(
        weather_rows["DATE"], errors="coerce"
    ).dt.date
    weather_rows = weather_rows.dropna(
        subset=["City", "Timezone", "_weather_date"]
    )
    if weather_rows.duplicated(["City", "_weather_date"]).any():
        raise ValueError("Weather must have one row per city and local date.")
    timezone_counts = weather_rows.groupby("City")["Timezone"].nunique()
    if (timezone_counts > 1).any():
        raise ValueError("Each weather city must have one unambiguous timezone.")
    city_timezones = (
        weather_rows.drop_duplicates("City")
        .set_index("City")["Timezone"]
        .to_dict()
    )

    sensor_rows = sensors.copy()
    parsed_timestamps = [
        _parse_aware_utc_timestamp(value)
        for value in sensor_rows["timestamp"]
    ]
    sensor_rows["_timestamp_utc"] = [
        timestamp for timestamp, _ in parsed_timestamps
    ]
    timezone_missing_count = sum(
        timezone_missing for _, timezone_missing in parsed_timestamps
    )
    valid_sensor_rows = sensor_rows.dropna(
        subset=["container_id", "_timestamp_utc"]
    ).copy()
    valid_sensor_rows["_utc_calendar_date"] = (
        valid_sensor_rows["_timestamp_utc"].dt.date
    )
    weather_dates = set(weather_rows["_weather_date"])
    sensor_utc_dates = set(valid_sensor_rows["_utc_calendar_date"])
    preliminary_date_overlap = len(weather_dates.intersection(sensor_utc_dates))

    result = {
        "status": None,
        "weather_rows": len(weather),
        "sensor_rows": len(sensors),
        "valid_sensor_timestamps": len(valid_sensor_rows),
        "timezone_missing_sensor_timestamps": timezone_missing_count,
        "invalid_sensor_timestamps": (
            len(sensors) - len(valid_sensor_rows) - timezone_missing_count
        ),
        "mapped_sensor_rows": 0,
        "location_matches": 0,
        "matched_rows": 0,
        "preliminary_utc_calendar_date_overlap": preliminary_date_overlap,
        "matches": pd.DataFrame(),
    }

    if container_to_city is None:
        result["status"] = "missing_location_mapping"
        return result
    if not isinstance(container_to_city, dict):
        raise ValueError("container_to_city must be a mapping dictionary.")
    if any(
        not isinstance(container, str)
        or not container.strip()
        or not isinstance(city, str)
        or not city.strip()
        for container, city in container_to_city.items()
    ):
        raise ValueError("Location mappings must use non-empty string IDs and cities.")
    if valid_sensor_rows.empty:
        result["status"] = "no_timezone_aware_sensor_timestamps"
        return result

    valid_sensor_rows["_weather_city"] = valid_sensor_rows["container_id"].map(
        container_to_city
    )
    mapped = valid_sensor_rows.dropna(subset=["_weather_city"]).copy()
    result["mapped_sensor_rows"] = len(mapped)
    result["location_matches"] = int(
        mapped["_weather_city"].isin(weather_rows["City"].unique()).sum()
    )
    mapped = mapped.loc[
        mapped["_weather_city"].isin(weather_rows["City"].unique())
    ].copy()

    if mapped.empty:
        result["status"] = "no_location_matches"
        return result

    local_dates = []
    for city, timestamp in zip(
        mapped["_weather_city"],
        mapped["_timestamp_utc"],
    ):
        timestamp = timestamp.to_pydatetime()
        try:
            local_timezone = ZoneInfo(city_timezones[city])
        except (KeyError, ZoneInfoNotFoundError) as error:
            raise ValueError(
                "Weather timezone for mapped city {!r} is unavailable.".format(city)
            ) from error
        local_dates.append(
            timestamp.astimezone(local_timezone).date()
        )
    mapped["_weather_local_date"] = local_dates

    matches = mapped.merge(
        weather_rows,
        left_on=["_weather_city", "_weather_local_date"],
        right_on=["City", "_weather_date"],
        how="inner",
        suffixes=("_sensor", "_weather"),
    )
    result["matched_rows"] = len(matches)
    result["matches"] = matches
    result["status"] = (
        "matched" if not matches.empty else "no_overlapping_city_dates"
    )
    return result
