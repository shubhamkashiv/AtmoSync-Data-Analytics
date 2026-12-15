"""Prepare licensed Kaggle context datasets; optionally stage them into Snowflake."""

from __future__ import annotations

import argparse
import csv
import io
import json
import shlex
import sys
import urllib.request
import zipfile
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import TextIO


ROOT = Path(__file__).resolve().parents[1]
STAGING = ROOT / "data" / "kaggle_staging"
SOURCES = {
    "weather": {
        "slug": "selfishgene/historical-hourly-weather-data",
        "version": 2,
        "url": "https://www.kaggle.com/datasets/selfishgene/historical-hourly-weather-data",
        "license": "Database: Open Database, Contents: Database Contents",
        "archive": "historical-hourly-weather-data-v2.zip",
    },
    "avocado": {
        "slug": "neuromusic/avocado-prices",
        "version": 1,
        "url": "https://www.kaggle.com/datasets/neuromusic/avocado-prices",
        "license": "Database: Open Database, Contents: © Original Authors",
        "archive": "avocado-prices-v1.zip",
    },
}
WEATHER_FIELDS = ("temperature", "humidity", "pressure", "wind_speed")
WEATHER_TABLE = "KAGGLE_CITY_WEATHER_DAILY"
AVOCADO_TABLE = "KAGGLE_AVOCADO_PRICES"
READER_ROLE_DEFAULT = "ATMOSYNC_SUPERSET_READONLY"

WEATHER_COLUMNS = (
    "OBSERVATION_DATE",
    "CITY",
    "COUNTRY",
    "LATITUDE",
    "LONGITUDE",
    "AVG_TEMP_C",
    "MIN_TEMP_C",
    "MAX_TEMP_C",
    "AVG_HUMIDITY_PCT",
    "MAX_HUMIDITY_PCT",
    "AVG_PRESSURE_HPA",
    "AVG_WIND_SPEED_MPS",
    "TEMP_READING_COUNT",
    "HUMIDITY_READING_COUNT",
    "SOURCE_DATASET",
    "SOURCE_LICENSE",
    "SOURCE_URL",
    "DATASET_VERSION",
)
AVOCADO_COLUMNS = (
    "OBSERVATION_DATE",
    "REGION",
    "PRODUCT_TYPE",
    "AVG_PRICE_USD_PER_AVOCADO",
    "TOTAL_VOLUME_UNITS",
    "PLU_4046_UNITS",
    "PLU_4225_UNITS",
    "PLU_4770_UNITS",
    "TOTAL_BAGS",
    "SMALL_BAGS",
    "LARGE_BAGS",
    "XLARGE_BAGS",
    "YEAR",
    "SOURCE_DATASET",
    "SOURCE_LICENSE",
    "SOURCE_URL",
    "DATASET_VERSION",
)


def download_dataset(name: str, cache_dir: Path = STAGING) -> Path:
    source = SOURCES[name]
    cache_dir.mkdir(parents=True, exist_ok=True)
    archive_path = cache_dir / source["archive"]
    if not archive_path.exists():
        url = (
            "https://www.kaggle.com/api/v1/datasets/download/"
            f"{source['slug']}?datasetVersionNumber={source['version']}"
        )
        request = urllib.request.Request(
            url, headers={"User-Agent": "AtmoSync-Data-Analytics/1.0"}
        )
        with urllib.request.urlopen(request, timeout=90) as response:
            if response.status != 200:
                raise RuntimeError(f"Kaggle download failed for {name}")
            archive_path.write_bytes(response.read())
    if not zipfile.is_zipfile(archive_path):
        archive_path.unlink(missing_ok=True)
        raise RuntimeError(f"Kaggle did not return a valid archive for {name}")
    return archive_path


def member_name(archive: zipfile.ZipFile, filename: str) -> str:
    matches = [name for name in archive.namelist() if Path(name).name.lower() == filename.lower()]
    if len(matches) != 1:
        raise ValueError(f"Expected one {filename} file in the Kaggle archive")
    return matches[0]


def open_csv(archive: zipfile.ZipFile, filename: str) -> TextIO:
    return io.TextIOWrapper(
        archive.open(member_name(archive, filename)), encoding="utf-8-sig", newline=""
    )


def number(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    try:
        return float(value)
    except ValueError as error:
        raise ValueError(f"Unexpected non-numeric weather value: {value!r}") from error


def kelvin_to_celsius(value: float | None) -> float | None:
    """The source's OpenWeatherMap temperature series is stored in kelvin."""
    return round(value - 273.15, 4) if value is not None else None


def parse_observation_date(value: str) -> date:
    value = value.strip()
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%m/%d/%y"):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            pass
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"Unrecognized Kaggle date value: {value!r}") from error


def output_label(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return path.name


def _new_group() -> dict[str, float | int | None]:
    return {
        "temp_sum": 0.0,
        "temp_count": 0,
        "temp_min": None,
        "temp_max": None,
        "humidity_sum": 0.0,
        "humidity_count": 0,
        "humidity_max": None,
        "pressure_sum": 0.0,
        "pressure_count": 0,
        "wind_sum": 0.0,
        "wind_count": 0,
    }


def _add(group: dict[str, float | int | None], prefix: str, value: float | None) -> None:
    if value is None:
        return
    count_key = f"{prefix}_count"
    sum_key = f"{prefix}_sum"
    group[count_key] = int(group[count_key] or 0) + 1
    group[sum_key] = float(group[sum_key] or 0.0) + value
    if prefix in {"temp", "humidity"}:
        min_key = f"{prefix}_min" if prefix == "temp" else None
        max_key = f"{prefix}_max"
        if min_key:
            previous_min = group[min_key]
            group[min_key] = value if previous_min is None else min(float(previous_min), value)
        previous_max = group[max_key]
        group[max_key] = value if previous_max is None else max(float(previous_max), value)


def _average(group: dict[str, float | int | None], prefix: str) -> float | None:
    count = int(group[f"{prefix}_count"] or 0)
    return round(float(group[f"{prefix}_sum"] or 0.0) / count, 4) if count else None


def prepare_weather(archive_path: Path, output_path: Path) -> dict[str, object]:
    groups: dict[tuple[date, str], dict[str, float | int | None]] = defaultdict(_new_group)
    cities: dict[str, dict[str, str]] = {}
    with zipfile.ZipFile(archive_path) as archive:
        with open_csv(archive, "city_attributes.csv") as attrs_file:
            for row in csv.DictReader(attrs_file):
                cities[row["City"]] = row

        streams = [open_csv(archive, f"{field}.csv") for field in WEATHER_FIELDS]
        try:
            readers = [csv.DictReader(stream) for stream in streams]
            headers = [reader.fieldnames or [] for reader in readers]
            city_columns = set(headers[0][1:])
            if any(set(header[1:]) != city_columns for header in headers[1:]):
                raise ValueError("Weather files do not have matching city columns")
            missing_metadata = city_columns.difference(cities)
            if missing_metadata:
                raise ValueError("Weather columns lack city metadata")

            hour_count = 0
            for records in zip(*readers, strict=True):
                timestamps = [record.get("datetime", "") for record in records]
                if not timestamps[0] or any(value != timestamps[0] for value in timestamps[1:]):
                    raise ValueError("Kaggle weather metric files have mismatched hourly timestamps")
                observed_on = parse_observation_date(timestamps[0])
                hour_count += 1
                for city in city_columns:
                    metrics = [number(record.get(city)) for record in records]
                    metrics[0] = kelvin_to_celsius(metrics[0])
                    if all(value is None for value in metrics):
                        continue
                    group = groups[(observed_on, city)]
                    for prefix, value in zip(("temp", "humidity", "pressure", "wind"), metrics, strict=True):
                        _add(group, prefix, value)
        finally:
            for stream in streams:
                stream.close()

    source = SOURCES["weather"]
    with output_path.open("w", encoding="utf-8", newline="") as out_file:
        writer = csv.DictWriter(out_file, fieldnames=WEATHER_COLUMNS)
        writer.writeheader()
        for (observed_on, city), group in sorted(groups.items()):
            attrs = cities[city]
            writer.writerow(
                {
                    "OBSERVATION_DATE": observed_on.isoformat(),
                    "CITY": city,
                    "COUNTRY": attrs["Country"],
                    "LATITUDE": number(attrs["Latitude"]),
                    "LONGITUDE": number(attrs["Longitude"]),
                    "AVG_TEMP_C": _average(group, "temp"),
                    "MIN_TEMP_C": group["temp_min"],
                    "MAX_TEMP_C": group["temp_max"],
                    "AVG_HUMIDITY_PCT": _average(group, "humidity"),
                    "MAX_HUMIDITY_PCT": group["humidity_max"],
                    "AVG_PRESSURE_HPA": _average(group, "pressure"),
                    "AVG_WIND_SPEED_MPS": _average(group, "wind"),
                    "TEMP_READING_COUNT": group["temp_count"],
                    "HUMIDITY_READING_COUNT": group["humidity_count"],
                    "SOURCE_DATASET": source["slug"],
                    "SOURCE_LICENSE": source["license"],
                    "SOURCE_URL": source["url"],
                    "DATASET_VERSION": source["version"],
                }
            )
    return {
        "source": source["slug"],
        "version": source["version"],
        "hourly_rows": hour_count,
        "cities": len(city_columns),
        "daily_city_rows": len(groups),
        "date_min": min(day for day, _ in groups).isoformat(),
        "date_max": max(day for day, _ in groups).isoformat(),
        "output": output_label(output_path),
    }


def _avocado_value(row: dict[str, str], key: str) -> float | None:
    value = row.get(key, "").strip()
    return float(value) if value else None


def prepare_avocado(archive_path: Path, output_path: Path) -> dict[str, object]:
    source = SOURCES["avocado"]
    dates: list[date] = []
    regions: set[str] = set()
    types: set[str] = set()
    seen_keys: set[tuple[date, str, str]] = set()
    rows_written = 0
    null_prices = 0
    with zipfile.ZipFile(archive_path) as archive, open_csv(archive, "avocado.csv") as in_file:
        reader = csv.DictReader(in_file)
        with output_path.open("w", encoding="utf-8", newline="") as out_file:
            writer = csv.DictWriter(out_file, fieldnames=AVOCADO_COLUMNS)
            writer.writeheader()
            for row in reader:
                observed_on = parse_observation_date(row["Date"])
                region = row["region"].strip()
                product_type = row["type"].strip().upper()
                key = (observed_on, region, product_type)
                if key in seen_keys:
                    raise ValueError("Duplicate date/region/product-type key in avocado data")
                seen_keys.add(key)
                price = _avocado_value(row, "AveragePrice")
                if price is None or price < 0:
                    null_prices += 1
                writer.writerow(
                    {
                        "OBSERVATION_DATE": observed_on.isoformat(),
                        "REGION": region,
                        "PRODUCT_TYPE": product_type,
                        "AVG_PRICE_USD_PER_AVOCADO": price,
                        "TOTAL_VOLUME_UNITS": _avocado_value(row, "Total Volume"),
                        "PLU_4046_UNITS": _avocado_value(row, "4046"),
                        "PLU_4225_UNITS": _avocado_value(row, "4225"),
                        "PLU_4770_UNITS": _avocado_value(row, "4770"),
                        "TOTAL_BAGS": _avocado_value(row, "Total Bags"),
                        "SMALL_BAGS": _avocado_value(row, "Small Bags"),
                        "LARGE_BAGS": _avocado_value(row, "Large Bags"),
                        "XLARGE_BAGS": _avocado_value(row, "XLarge Bags"),
                        "YEAR": int(row["year"]),
                        "SOURCE_DATASET": source["slug"],
                        "SOURCE_LICENSE": source["license"],
                        "SOURCE_URL": source["url"],
                        "DATASET_VERSION": source["version"],
                    }
                )
                dates.append(observed_on)
                regions.add(region)
                types.add(product_type)
                rows_written += 1
    return {
        "source": source["slug"],
        "version": source["version"],
        "rows": rows_written,
        "regions": len(regions),
        "product_types": sorted(types),
        "duplicate_keys": 0,
        "null_or_negative_prices": null_prices,
        "date_min": min(dates).isoformat(),
        "date_max": max(dates).isoformat(),
        "output": output_label(output_path),
    }


TABLE_DDL = {
    WEATHER_TABLE: f"""
CREATE TABLE {WEATHER_TABLE} (
  OBSERVATION_DATE DATE NOT NULL,
  CITY VARCHAR NOT NULL,
  COUNTRY VARCHAR,
  LATITUDE FLOAT,
  LONGITUDE FLOAT,
  AVG_TEMP_C FLOAT,
  MIN_TEMP_C FLOAT,
  MAX_TEMP_C FLOAT,
  AVG_HUMIDITY_PCT FLOAT,
  MAX_HUMIDITY_PCT FLOAT,
  AVG_PRESSURE_HPA FLOAT,
  AVG_WIND_SPEED_MPS FLOAT,
  TEMP_READING_COUNT NUMBER(10,0),
  HUMIDITY_READING_COUNT NUMBER(10,0),
  SOURCE_DATASET VARCHAR,
  SOURCE_LICENSE VARCHAR,
  SOURCE_URL VARCHAR,
  DATASET_VERSION NUMBER(4,0)
)""",
    AVOCADO_TABLE: f"""
CREATE TABLE {AVOCADO_TABLE} (
  OBSERVATION_DATE DATE NOT NULL,
  REGION VARCHAR NOT NULL,
  PRODUCT_TYPE VARCHAR NOT NULL,
  AVG_PRICE_USD_PER_AVOCADO NUMBER(12,4),
  TOTAL_VOLUME_UNITS FLOAT,
  PLU_4046_UNITS FLOAT,
  PLU_4225_UNITS FLOAT,
  PLU_4770_UNITS FLOAT,
  TOTAL_BAGS FLOAT,
  SMALL_BAGS FLOAT,
  LARGE_BAGS FLOAT,
  XLARGE_BAGS FLOAT,
  YEAR NUMBER(4,0),
  SOURCE_DATASET VARCHAR,
  SOURCE_LICENSE VARCHAR,
  SOURCE_URL VARCHAR,
  DATASET_VERSION NUMBER(4,0)
)""",
}


def parse_env(path: Path) -> dict[str, str]:
    values = {}
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator or not key.strip().replace("_", "").isalnum():
            raise ValueError(f"Invalid loader setting on line {line_number}")
        parts = shlex.split(value, comments=True, posix=True)
        values[key.strip()] = parts[0].replace("$$", "$") if parts else ""
    return values


def load_to_snowflake(profile_path: Path, files: dict[str, Path]) -> dict[str, int]:
    from snowflake.connector import connect

    values = parse_env(profile_path)
    required = (
        "SNOWFLAKE_ACCOUNT",
        "SNOWFLAKE_USERNAME",
        "SNOWFLAKE_PASSWORD",
        "SNOWFLAKE_ROLE",
        "SNOWFLAKE_WAREHOUSE",
        "SNOWFLAKE_DATABASE",
        "SNOWFLAKE_SCHEMA",
    )
    missing = [key for key in required if not values.get(key)]
    if missing:
        raise ValueError("Set loader settings: " + ", ".join(missing))
    if any("REPLACE_WITH" in values[key].upper() for key in required):
        raise ValueError("Replace placeholder loader settings before loading")

    conn = connect(
        account=values["SNOWFLAKE_ACCOUNT"],
        user=values["SNOWFLAKE_USERNAME"],
        password=values["SNOWFLAKE_PASSWORD"],
        role=values["SNOWFLAKE_ROLE"],
        warehouse=values["SNOWFLAKE_WAREHOUSE"],
        database=values["SNOWFLAKE_DATABASE"],
        schema=values["SNOWFLAKE_SCHEMA"],
        login_timeout=30,
        network_timeout=90,
    )
    counts: dict[str, int] = {}
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT CURRENT_ROLE(), CURRENT_DATABASE(), CURRENT_SCHEMA()")
            role, database, schema = (str(value) for value in cursor.fetchone())
            if database.upper() != "ATMOSYNC_DB" or schema.upper() != "ANALYTICS":
                raise RuntimeError("Loader must target ATMOSYNC_DB.ANALYTICS")
            for table, filepath in ((WEATHER_TABLE, files["weather"]), (AVOCADO_TABLE, files["avocado"])):
                cursor.execute(
                    f"SELECT COUNT(*) FROM {database}.INFORMATION_SCHEMA.TABLES "
                    "WHERE UPPER(TABLE_SCHEMA) = %s AND UPPER(TABLE_NAME) = %s "
                    "AND TABLE_TYPE = 'BASE TABLE'",
                    (schema.upper(), table),
                )
                exists = cursor.fetchone()[0] > 0
                if exists:
                    cursor.execute(
                        f"SELECT COUNT_IF(SOURCE_DATASET IS NULL OR SOURCE_DATASET <> %s) "
                        f"FROM {database}.{schema}.{table}",
                        (SOURCES["weather" if table == WEATHER_TABLE else "avocado"]["slug"],),
                    )
                    foreign_rows = int(cursor.fetchone()[0] or 0)
                    if foreign_rows:
                        raise RuntimeError(
                            f"{database}.{schema}.{table} contains rows outside this Kaggle loader; refusing to replace it"
                        )
                    cursor.execute(f"TRUNCATE TABLE {database}.{schema}.{table}")
                else:
                    cursor.execute(TABLE_DDL[table])
                staged_path = filepath.resolve().as_posix()
                cursor.execute(
                    f"PUT file://{staged_path} @%{table} AUTO_COMPRESS=TRUE OVERWRITE=TRUE"
                )
                cursor.fetchall()
                cursor.execute(
                    f"COPY INTO {database}.{schema}.{table} FROM @%{table} "
                    "FILE_FORMAT=(TYPE=CSV SKIP_HEADER=1 FIELD_OPTIONALLY_ENCLOSED_BY='\"' "
                    "EMPTY_FIELD_AS_NULL=TRUE) ON_ERROR='ABORT_STATEMENT' PURGE=TRUE"
                )
                loaded = sum(int(result[3]) for result in cursor.fetchall())
                cursor.execute(f"SELECT COUNT(*) FROM {database}.{schema}.{table}")
                counts[table] = int(cursor.fetchone()[0])
                if counts[table] != loaded:
                    raise RuntimeError(f"Snowflake row-count check failed for {table}")
                reader_role = values.get("SNOWFLAKE_READER_ROLE", READER_ROLE_DEFAULT)
                if not reader_role.replace("_", "").isalnum():
                    raise ValueError("SNOWFLAKE_READER_ROLE must be a simple role identifier")
                cursor.execute(f"GRANT SELECT ON TABLE {database}.{schema}.{table} TO ROLE {reader_role}")
                print(f"Loaded {counts[table]:,} rows into {database}.{schema}.{table} using role {role}.")
    finally:
        conn.close()
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--load", action="store_true", help="Create the two tables and load them to Snowflake")
    parser.add_argument(
        "--snowflake-env",
        type=Path,
        default=ROOT / "deployment" / "data" / "snowflake-loader.env",
        help="Ignored writer profile used only with --load",
    )
    args = parser.parse_args()
    try:
        STAGING.mkdir(parents=True, exist_ok=True)
        weather_archive = download_dataset("weather")
        avocado_archive = download_dataset("avocado")
        weather_csv = STAGING / f"{WEATHER_TABLE}.csv"
        avocado_csv = STAGING / f"{AVOCADO_TABLE}.csv"
        profiles = {
            "weather": prepare_weather(weather_archive, weather_csv),
            "avocado": prepare_avocado(avocado_archive, avocado_csv),
        }
        profile_path = STAGING / "profile.json"
        profile_path.write_text(json.dumps(profiles, indent=2), encoding="utf-8")
        print(json.dumps(profiles, indent=2))
        if args.load:
            if not args.snowflake_env.is_file():
                raise ValueError(
                    f"Loader profile not found: {args.snowflake_env}. Copy the example and set a Snowflake role with CREATE TABLE access."
                )
            counts = load_to_snowflake(args.snowflake_env, {"weather": weather_csv, "avocado": avocado_csv})
            print("Snowflake load counts: " + json.dumps(counts, sort_keys=True))
    except Exception as error:
        print(f"Kaggle preparation/load failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
