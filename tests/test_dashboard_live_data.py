"""Tests for read-only live dashboard data access and risk presentation."""

from datetime import datetime

from dashboard import live_data


class FakePostgresConnection:
    def __init__(self):
        self.queries = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query):
        self.queries.append(query)
        if "FROM containers AS c" in query:
            return self
        return self

    def fetchall(self):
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
    assert result["outbox"] == {"delivered": 30, "pending": 0, "failed": 0}
    assert connect_args["row_factory"] is live_data.dict_row
    assert len(connection.queries) == 2
    assert all(query.lstrip().startswith("SELECT") for query in connection.queries)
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
    assert connection.closed
    assert all(
        query.lstrip().upper().startswith("SELECT")
        for query in connection.cursor_instance.queries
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
