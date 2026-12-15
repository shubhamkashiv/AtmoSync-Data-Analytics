"""Read-only live data access for the Streamlit operations dashboard."""

import os
from pathlib import Path

import pandas as pd
import psycopg
import snowflake.connector
from dotenv import load_dotenv
from psycopg.rows import dict_row

from pipeline.weather_sensor import align_weather_sensor_observations
from pipeline.spoilage_predictor import assess_spoilage_risk


POSTGRES_CONTAINERS_QUERY = """
SELECT c.container_id, c.product, c.origin, c.destination,
       c.min_temp_c, c.max_temp_c, c.max_humidity_pct, c.max_vibration_g,
       r.event_id, r.event_time, r.temperature_c, r.humidity_pct, r.vibration_g
FROM containers AS c
LEFT JOIN LATERAL (
    SELECT event_id, event_time, temperature_c, humidity_pct, vibration_g
    FROM sensor_readings
    WHERE container_id = c.container_id
    ORDER BY event_time DESC, received_at DESC
    LIMIT 1
) AS r ON TRUE
ORDER BY c.container_id
"""

POSTGRES_RECENT_READINGS_QUERY = """
SELECT c.container_id, c.min_temp_c, c.max_temp_c, c.max_humidity_pct,
       c.max_vibration_g, r.event_time AS timestamp,
       r.temperature_c AS temperature, r.humidity_pct AS humidity,
       r.vibration_g AS vibration
FROM containers AS c
JOIN LATERAL (
    SELECT event_time, temperature_c, humidity_pct, vibration_g
    FROM sensor_readings
    WHERE container_id = c.container_id
      AND event_time >= NOW() - INTERVAL '24 hours'
    ORDER BY event_time DESC, received_at DESC
    LIMIT 500
) AS r ON TRUE
ORDER BY c.container_id, r.event_time
"""

POSTGRES_OUTBOX_QUERY = """
SELECT COUNT(*) FILTER (WHERE delivered_at IS NOT NULL)::int AS delivered,
       COUNT(*) FILTER (WHERE delivered_at IS NULL)::int AS pending,
       COUNT(*) FILTER (
           WHERE delivered_at IS NULL AND last_error IS NOT NULL
       )::int AS failed
FROM event_outbox
"""

SNOWFLAKE_SUMMARY_QUERY = """
SELECT COUNT(*) AS TOTAL_READINGS,
       COUNT(DISTINCT EVENT_ID) AS DISTINCT_EVENT_IDS,
       COUNT_IF(EVENT_ID IS NOT NULL) AS EVENT_ID_READINGS
FROM SENSOR_READINGS
"""

SNOWFLAKE_TREND_QUERY = """
WITH utc_clock AS (
    SELECT CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ AS now_utc
)
SELECT DATE_TRUNC('HOUR', readings.TIMESTAMP) AS HOUR,
       COUNT(*) AS READING_COUNT,
       AVG(readings.TEMPERATURE) AS AVG_TEMPERATURE,
       AVG(readings.HUMIDITY) AS AVG_HUMIDITY
FROM SENSOR_READINGS AS readings
CROSS JOIN utc_clock
WHERE readings.TIMESTAMP >= DATEADD(DAY, -7, utc_clock.now_utc)
  AND readings.TIMESTAMP < utc_clock.now_utc
GROUP BY 1
ORDER BY 1
"""

SNOWFLAKE_RECENT_QUERY = """
SELECT EVENT_ID, CONTAINER_ID, TIMESTAMP, TEMPERATURE, HUMIDITY, VIBRATION,
       PRODUCT, SOURCE
FROM SENSOR_READINGS
ORDER BY TIMESTAMP DESC
LIMIT 500
"""

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class DashboardConfigurationError(ValueError):
    """Raised when live dashboard data-source configuration is incomplete."""


def _read_environment():
    load_dotenv()


def load_postgres_analytics():
    """Read current containers, recent readings, and outbox counts."""
    _read_environment()
    required = ("POSTGRES_PASSWORD",)
    missing = [name for name in required if not os.environ.get(name, "").strip()]
    if missing:
        raise DashboardConfigurationError(
            "Missing PostgreSQL settings: " + ", ".join(missing)
        )

    connection = psycopg.connect(
        host=os.environ.get("DATABASE_HOST", "127.0.0.1"),
        port=int(os.environ.get("DATABASE_PORT", "5434")),
        dbname=os.environ.get("POSTGRES_DB", "atmosync"),
        user=os.environ.get("POSTGRES_USER", "atmosync_app"),
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=5,
        row_factory=dict_row,
    )
    try:
        with connection:
            containers = connection.execute(POSTGRES_CONTAINERS_QUERY).fetchall()
            recent_readings = connection.execute(
                POSTGRES_RECENT_READINGS_QUERY
            ).fetchall()
            outbox = connection.execute(POSTGRES_OUTBOX_QUERY).fetchone()
    finally:
        connection.close()

    for reading in recent_readings:
        timestamp = reading.get("timestamp")
        if hasattr(timestamp, "isoformat"):
            reading["timestamp"] = timestamp.isoformat()

    return {
        "containers": containers,
        "recent_readings": recent_readings,
        "outbox": outbox,
    }


def load_snowflake_analytics():
    """Read Snowflake event counts and seven-day UTC trends without writes."""
    _read_environment()
    required = ("SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER", "SNOWFLAKE_PASSWORD")
    missing = [name for name in required if not os.environ.get(name, "").strip()]
    if missing:
        raise DashboardConfigurationError(
            "Missing Snowflake settings: " + ", ".join(missing)
        )

    authenticator = os.environ.get(
        "SNOWFLAKE_AUTHENTICATOR", "snowflake"
    ).strip().lower()
    if authenticator != "snowflake":
        raise DashboardConfigurationError(
            "The live dashboard requires unattended password authentication "
            "(SNOWFLAKE_AUTHENTICATOR=snowflake)."
        )

    connection = snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"].strip(),
        user=os.environ["SNOWFLAKE_USER"].strip(),
        password=os.environ["SNOWFLAKE_PASSWORD"],
        authenticator=authenticator,
        warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE", "ATMOSYNC_WH"),
        database=os.environ.get("SNOWFLAKE_DATABASE", "ATMOSYNC_DB"),
        schema=os.environ.get("SNOWFLAKE_SCHEMA", "RAW_DATA"),
        role=os.environ.get("SNOWFLAKE_ROLE", "SYSADMIN"),
        login_timeout=15,
        network_timeout=20,
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(SNOWFLAKE_SUMMARY_QUERY)
            summary_row = cursor.fetchone()
            summary_columns = [column[0].lower() for column in cursor.description]
            summary = dict(zip(summary_columns, summary_row))

            cursor.execute(SNOWFLAKE_TREND_QUERY)
            trend_columns = [column[0].lower() for column in cursor.description]
            trends = [
                dict(zip(trend_columns, row))
                for row in cursor.fetchall()
            ]

            cursor.execute(SNOWFLAKE_RECENT_QUERY)
            recent_columns = [column[0].lower() for column in cursor.description]
            recent = [
                dict(zip(recent_columns, row))
                for row in cursor.fetchall()
            ]
    finally:
        connection.close()

    return {"summary": summary, "trends": trends, "recent": recent}


def load_weather_sensor_context():
    """Load checked-in weather and simulated sensor files without joining blindly."""
    weather_path = (
        PROJECT_ROOT / "datasets" / "processed" / "cleaned_weather_data.csv"
    )
    sensor_path = (
        PROJECT_ROOT / "datasets" / "processed" / "simulated_iot_data.csv"
    )
    for path in (weather_path, sensor_path):
        if not path.is_file():
            raise FileNotFoundError(
                "Required local context dataset is missing: {}".format(path.name)
            )

    weather = pd.read_csv(weather_path, parse_dates=["DATE"])
    sensors = pd.read_csv(sensor_path, parse_dates=["timestamp"])
    alignment = align_weather_sensor_observations(
        weather,
        sensors,
        container_to_city=None,
    )
    return {
        "weather": weather,
        "sensors": sensors,
        "alignment": alignment,
    }


def assess_live_container(container):
    """Return a live container's current risk assessment or no-data state."""
    if container.get("event_id") is None:
        return {
            "risk_level": "NO_DATA",
            "deviation_count": 0,
            "reasons": [],
        }

    timestamp = container["event_time"]
    reading = {
        "container_id": container["container_id"],
        "timestamp": timestamp.isoformat()
        if hasattr(timestamp, "isoformat")
        else str(timestamp),
        "temperature": container["temperature_c"],
        "humidity": container["humidity_pct"],
        "vibration": container["vibration_g"],
    }
    return assess_spoilage_risk(
        reading,
        {
            "min_temp_c": container["min_temp_c"],
            "max_temp_c": container["max_temp_c"],
            "max_humidity_pct": container["max_humidity_pct"],
            "max_vibration_g": container["max_vibration_g"],
        },
    )
