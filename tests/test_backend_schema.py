"""Schema migration checks for the operational PostgreSQL pipeline."""

from pathlib import Path


MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "backend"
    / "migrations"
    / "001_operational_pipeline.sql"
)


def test_operational_migration_is_additive_and_retryable():
    sql = MIGRATION_PATH.read_text(encoding="utf-8")

    assert "BEGIN;" in sql
    assert "COMMIT;" in sql
    assert "ALTER TABLE sensor_readings" in sql
    assert "ADD COLUMN IF NOT EXISTS payload JSONB" in sql
    assert "ADD COLUMN IF NOT EXISTS payload_sha256 CHAR(64)" in sql
    assert "CREATE TABLE IF NOT EXISTS event_outbox" in sql
    assert "CREATE TABLE IF NOT EXISTS dead_letter_events" in sql
    assert "CREATE OR REPLACE VIEW mart_live_monitoring" in sql
    assert "DROP TABLE" not in sql.upper()
