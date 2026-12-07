from pathlib import Path


SCHEMA_PATH = (
    Path(__file__).resolve().parents[1] / "sql" / "snowflake_schema.sql"
)


def test_schema_defines_writer_database_schema_and_columns():
    sql = SCHEMA_PATH.read_text(encoding="utf-8")

    assert "CREATE DATABASE IF NOT EXISTS ATMOSYNC_DB" in sql
    assert "CREATE SCHEMA IF NOT EXISTS ATMOSYNC_DB.RAW_DATA" in sql
    assert (
        "CREATE TABLE IF NOT EXISTS "
        "ATMOSYNC_DB.RAW_DATA.SENSOR_READINGS" in sql
    )
    assert "CONTAINER_ID VARCHAR(50)" in sql
    assert "TIMESTAMP TIMESTAMP_NTZ" in sql
    assert "TEMPERATURE FLOAT" in sql
    assert "HUMIDITY FLOAT" in sql
    assert "VIBRATION FLOAT" in sql
    assert "INGESTED_AT TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()" in sql
