"""Tests for read-only live dashboard data access and risk presentation."""

from datetime import datetime

from dashboard import live_data


class FakePostgresConnection:
    def __init__(self):
        self.queries = []
        self.closed = False
        self.current_query = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query):
        self.queries.append(query)
        self.current_query = query
        return self

    def fetchall(self):
        if self.current_query == live_data.POSTGRES_RECENT_READINGS_QUERY:
            return [
                {
                    "container_id": "C-1",
                    "timestamp": datetime(2026, 12, 12, 10, 0),
                    "temperature": 4.0,
                    "humidity": 70.0,
                    "vibration": 0.2,
                    "min_temp_c": 2.0,
                    "max_temp_c": 8.0,
                    "max_humidity_pct": 85.0,
                    "max_vibration_g": 0.5,
                }
            ]
        return [{"container_id": "C-1", "event_id": "event-1"}]

    def fetchone(self):
        return {"delivered": 30, "pending": 0, "failed": 0}

    def close(self):
        self.closed = True


def test_postgres_dashboard_reads_live_containers_and_outbox(monkeypatch):
    connection = FakePostgresConnection()
    connect_args = {}
    monkeypatch.setattr(live_data.psycopg, "connect", lambda **kwargs: (
        connect_args.update(kwargs) or connection
    ))
    monkeypatch.setenv("POSTGRES_DB", "atmosync")
    monkeypatch.setenv("POSTGRES_USER", "dashboard_reader")
    monkeypatch.setenv("POSTGRES_PASSWORD", "test-only")

    result = live_data.load_postgres_analytics()

    assert result["containers"] == [
        {"container_id": "C-1", "event_id": "event-1"}
    ]
    assert len(result["recent_readings"]) == 1
    assert result["recent_readings"][0]["timestamp"] == (
        "2026-12-12T10:00:00"
    )
    assert result["outbox"] == {"delivered": 30, "pending": 0, "failed": 0}
    assert connect_args["row_factory"] is live_data.dict_row
    assert len(connection.queries) == 3
    assert all(query.lstrip().startswith("SELECT") for query in connection.queries)
    assert "NOW() - INTERVAL '24 hours'" in (
        live_data.POSTGRES_RECENT_READINGS_QUERY
    )
    assert "LIMIT 500" in live_data.POSTGRES_RECENT_READINGS_QUERY
    assert connection.closed


class FakeSnowflakeCursor:
    def __init__(self):
        self.description = []
        self.result = []
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query):
        self.queries.append(query)
        if query == live_data.SNOWFLAKE_SUMMARY_QUERY:
            self.description = [
                ("TOTAL_READINGS",),
                ("DISTINCT_EVENT_IDS",),
                ("EVENT_ID_READINGS",),
            ]
            self.result = [(30, 30, 30)]
        else:
            self.description = []
            self.result = []

    def fetchone(self):
        return self.result[0]

    def fetchall(self):
        return self.result


class FakeSnowflakeConnection:
    def __init__(self):
        self.cursor_instance = FakeSnowflakeCursor()
        self.closed = False

    def cursor(self):
        return self.cursor_instance

    def close(self):
        self.closed = True


def test_snowflake_dashboard_uses_unattended_role_and_read_only_queries(
    monkeypatch,
):
    connection = FakeSnowflakeConnection()
    connect_args = {}

    def connect(**kwargs):
        connect_args.update(kwargs)
        return connection

    monkeypatch.setattr(live_data.snowflake.connector, "connect", connect)
    monkeypatch.setenv("SNOWFLAKE_ACCOUNT", "test-account")
    monkeypatch.setenv("SNOWFLAKE_USER", "test-user")
    monkeypatch.setenv("SNOWFLAKE_PASSWORD", "test-only")
    monkeypatch.setenv("SNOWFLAKE_AUTHENTICATOR", "snowflake")
    monkeypatch.setenv("SNOWFLAKE_ROLE", "SYSADMIN")
    monkeypatch.setenv("SNOWFLAKE_DATABASE", "CUSTOM_DB")
    monkeypatch.setenv("SNOWFLAKE_SCHEMA", "CUSTOM_SCHEMA")

    result = live_data.load_snowflake_analytics()

    assert result["summary"] == {
        "total_readings": 30,
        "distinct_event_ids": 30,
        "event_id_readings": 30,
    }
    assert result["trends"] == []
    assert result["recent"] == []
    assert connect_args["role"] == "SYSADMIN"
    assert connect_args["password"] == "test-only"
    assert connect_args["database"] == "CUSTOM_DB"
    assert connect_args["schema"] == "CUSTOM_SCHEMA"
    assert connection.closed
    assert all(
        query.lstrip().upper().startswith(("SELECT", "WITH"))
        for query in connection.cursor_instance.queries
    )
    assert all(
        "ATMOSYNC_DB.RAW_DATA.SENSOR_READINGS" not in query
        and "FROM SENSOR_READINGS" in query
        for query in connection.cursor_instance.queries
    )
    assert "CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())" in (
        live_data.SNOWFLAKE_TREND_QUERY
    )
    assert "readings.TIMESTAMP < utc_clock.now_utc" in (
        live_data.SNOWFLAKE_TREND_QUERY
    )


def test_dashboard_risk_uses_registered_limits_and_handles_no_data():
    no_data = live_data.assess_live_container({"event_id": None})
    assert no_data["risk_level"] == "NO_DATA"

    risk = live_data.assess_live_container(
        {
            "container_id": "C-1",
            "event_id": "event-1",
            "event_time": datetime(2026, 12, 12, 10, 0),
            "temperature_c": 9.0,
            "humidity_pct": 90.0,
            "vibration_g": 0.7,
            "min_temp_c": 2.0,
            "max_temp_c": 8.0,
            "max_humidity_pct": 85.0,
            "max_vibration_g": 0.5,
        }
    )

    assert risk["risk_level"] == "HIGH"
    assert risk["deviation_count"] == 3


def test_local_weather_sensor_context_does_not_invent_a_join():
    result = live_data.load_weather_sensor_context()

    assert not result["weather"].empty
    assert not result["sensors"].empty
    assert result["alignment"]["status"] == "missing_location_mapping"
    assert result["alignment"]["matched_rows"] == 0
    assert result["alignment"]["valid_sensor_timestamps"] == 0
    assert result["alignment"]["timezone_missing_sensor_timestamps"] == 30
    assert result["alignment"]["matches"].empty
    assert result["weather"]["DATE"].min().date().isoformat() == "2024-03-25"
    assert result["weather"]["DATE"].max().date().isoformat() == "2024-04-16"
    assert (
        result["sensors"]["timestamp"].min().date().isoformat()
        == "2026-11-23"
    )
