"""Tests for Snowflake sensor-reading persistence."""

import os
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

from pipeline.snowflake_writer import (
    SnowflakeConfig,
    SnowflakeConfigurationError,
    SnowflakeWriter,
    SnowflakeWriterError,
    validate_snowflake_config,
)


class SnowflakeConfigTests(unittest.TestCase):
    def test_validate_config_reports_configured_without_returning_values(self):
        environment = {
            "SNOWFLAKE_ACCOUNT": "account",
            "SNOWFLAKE_USER": "user",
            "SNOWFLAKE_PASSWORD": "secret",
        }
        with patch("pipeline.snowflake_writer.load_dotenv"), patch.dict(
            os.environ, environment, clear=True
        ):
            result = validate_snowflake_config()

        self.assertEqual(
            result,
            {"is_configured": True, "missing_variables": []},
        )

    def test_validate_config_reports_missing_username(self):
        environment = {
            "SNOWFLAKE_ACCOUNT": "account",
            "SNOWFLAKE_PASSWORD": "secret",
        }
        with patch("pipeline.snowflake_writer.load_dotenv"), patch.dict(
            os.environ, environment, clear=True
        ):
            result = validate_snowflake_config()

        self.assertEqual(
            result,
            {
                "is_configured": False,
                "missing_variables": ["SNOWFLAKE_USER"],
            },
        )

    def test_validate_config_reports_missing_password(self):
        environment = {
            "SNOWFLAKE_ACCOUNT": "account",
            "SNOWFLAKE_USER": "user",
        }
        with patch("pipeline.snowflake_writer.load_dotenv"), patch.dict(
            os.environ, environment, clear=True
        ):
            result = validate_snowflake_config()

        self.assertEqual(
            result,
            {
                "is_configured": False,
                "missing_variables": ["SNOWFLAKE_PASSWORD"],
            },
        )

    def test_validate_config_reports_multiple_missing_variables(self):
        environment = {"SNOWFLAKE_PASSWORD": "secret"}
        with patch("pipeline.snowflake_writer.load_dotenv"), patch.dict(
            os.environ, environment, clear=True
        ):
            result = validate_snowflake_config()

        self.assertEqual(
            result,
            {
                "is_configured": False,
                "missing_variables": ["SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER"],
            },
        )

    def test_reads_credentials_and_connection_settings_from_environment(self):
        environment = {
            "SNOWFLAKE_ACCOUNT": "account",
            "SNOWFLAKE_USER": "user",
            "SNOWFLAKE_PASSWORD": "password",
            "SNOWFLAKE_WAREHOUSE": "warehouse",
            "SNOWFLAKE_DATABASE": "database",
            "SNOWFLAKE_SCHEMA": "schema",
            "SNOWFLAKE_ROLE": "role",
        }
        with patch.dict(os.environ, environment, clear=True):
            config = SnowflakeConfig.from_env()

        self.assertEqual(config.account, "account")
        self.assertEqual(config.user, "user")
        self.assertEqual(config.password, "password")
        self.assertEqual(config.warehouse, "warehouse")
        self.assertEqual(config.database, "database")
        self.assertEqual(config.schema, "schema")
        self.assertEqual(config.role, "role")

    def test_requires_credentials_without_disclosing_values(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(SnowflakeConfigurationError) as error:
                SnowflakeConfig.from_env()

        self.assertIn("SNOWFLAKE_PASSWORD", str(error.exception))
        self.assertNotIn("secret", str(error.exception))


class SnowflakeWriterTests(unittest.TestCase):
    def setUp(self):
        self.config = SnowflakeConfig(
            account="account",
            user="user",
            password="secret",
        )
        self.reading = {
            "container_id": "CONTAINER-001",
            "timestamp": "2026-11-23T21:32:27.431",
            "temperature": 4.82,
            "humidity": 72.16,
            "vibration": 0.21,
        }

    @patch("pipeline.snowflake_writer.snowflake.connector.connect")
    def test_health_check_runs_read_only_query(self, connect_mock):
        connection = MagicMock()
        cursor = MagicMock()
        connection.cursor.return_value = cursor
        connect_mock.return_value = connection
        writer = SnowflakeWriter(self.config)

        self.assertTrue(writer.health_check())

        cursor.execute.assert_called_once_with("SELECT 1")
        cursor.close.assert_called_once_with()
        connect_mock.assert_called_once_with(
            account="account",
            user="user",
            password="secret",
            warehouse="ATMOSYNC_WH",
            database="ATMOSYNC_DB",
            schema="RAW_DATA",
            role="SYSADMIN",
            autocommit=True,
        )
        writer.close()

    @patch("pipeline.snowflake_writer.snowflake.connector.connect")
    def test_health_check_returns_false_and_discards_failed_connection(
        self, connect_mock
    ):
        connection = MagicMock()
        cursor = MagicMock()
        cursor.execute.side_effect = RuntimeError("query failed")
        connection.cursor.return_value = cursor
        connect_mock.return_value = connection
        writer = SnowflakeWriter(self.config)

        self.assertFalse(writer.health_check())

        cursor.execute.assert_called_once_with("SELECT 1")
        cursor.close.assert_called_once_with()
        connection.close.assert_called_once_with()
        writer.close()

    @patch("pipeline.snowflake_writer.snowflake.connector.connect")
    def test_health_check_returns_false_when_connection_fails(self, connect_mock):
        connect_mock.side_effect = RuntimeError("connection failed")
        writer = SnowflakeWriter(self.config)

        self.assertFalse(writer.health_check())

        connect_mock.assert_called_once()
        writer.close()

    @patch("pipeline.snowflake_writer.snowflake.connector.connect")
    def test_inserts_parameterized_values_and_reuses_connection(self, connect_mock):
        connection = MagicMock()
        cursor = MagicMock()
        connection.cursor.return_value = cursor
        connect_mock.return_value = connection
        writer = SnowflakeWriter(self.config)

        writer.insert_reading(self.reading)
        writer.insert_reading(self.reading)

        connect_mock.assert_called_once_with(
            account="account",
            user="user",
            password="secret",
            warehouse="ATMOSYNC_WH",
            database="ATMOSYNC_DB",
            schema="RAW_DATA",
            role="SYSADMIN",
            autocommit=True,
        )
        self.assertEqual(connection.cursor.call_count, 2)
        self.assertEqual(cursor.execute.call_count, 2)
        sql, parameters = cursor.execute.call_args.args
        self.assertIn("ATMOSYNC_DB.RAW_DATA.SENSOR_READINGS", sql)
        self.assertIn("VALUES (%s, %s, %s, %s, %s)", sql)
        self.assertEqual(
            parameters,
            (
                "CONTAINER-001",
                datetime(2026, 11, 23, 21, 32, 27, 431000),
                4.82,
                72.16,
                0.21,
            ),
        )
        self.assertEqual(cursor.close.call_count, 2)

        writer.close()
        connection.close.assert_called_once_with()

    @patch("pipeline.snowflake_writer.snowflake.connector.connect")
    def test_rejects_invalid_readings_without_connecting(self, connect_mock):
        writer = SnowflakeWriter(self.config)
        reading = self.reading.copy()
        reading["humidity"] = 101

        with self.assertRaises(SnowflakeWriterError):
            writer.insert_reading(reading)

        connect_mock.assert_not_called()

    @patch("pipeline.snowflake_writer.snowflake.connector.connect")
    def test_wraps_connection_errors_and_allows_close(self, connect_mock):
        connect_mock.side_effect = RuntimeError("connection failed")
        writer = SnowflakeWriter(self.config)

        with self.assertRaisesRegex(SnowflakeWriterError, "Snowflake insert failed"):
            writer.insert_reading(self.reading)

        writer.close()

    @patch("pipeline.snowflake_writer.snowflake.connector.connect")
    def test_insert_error_closes_cursor_and_discards_connection(self, connect_mock):
        connection = MagicMock()
        cursor = MagicMock()
        cursor.execute.side_effect = RuntimeError("insert failed")
        connection.cursor.return_value = cursor
        connect_mock.return_value = connection
        writer = SnowflakeWriter(self.config)

        with self.assertRaisesRegex(SnowflakeWriterError, "Snowflake insert failed"):
            writer.insert_reading(self.reading)

        cursor.close.assert_called_once_with()
        connection.close.assert_called_once_with()
        writer.close()

    @patch("pipeline.snowflake_writer.snowflake.connector.connect")
    def test_close_releases_connection_and_prevents_reuse(self, connect_mock):
        connection = MagicMock()
        connection.cursor.return_value = MagicMock()
        connect_mock.return_value = connection
        writer = SnowflakeWriter(self.config)
        writer.insert_reading(self.reading)

        writer.close()
        with self.assertRaisesRegex(SnowflakeWriterError, "writer is closed"):
            writer.insert_reading(self.reading)

        connection.close.assert_called_once_with()
        self.assertEqual(connect_mock.call_count, 1)


if __name__ == "__main__":
    unittest.main()
