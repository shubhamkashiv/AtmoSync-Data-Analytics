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

    def test_validate_config_rejects_whitespace_only_required_values(self):
        environment = {
            "SNOWFLAKE_ACCOUNT": " ",
            "SNOWFLAKE_USER": "\t",
            "SNOWFLAKE_PASSWORD": "\n",
        }
        with patch("pipeline.snowflake_writer.load_dotenv"), patch.dict(
            os.environ, environment, clear=True
        ):
            result = validate_snowflake_config()

        self.assertFalse(result["is_configured"])
        self.assertEqual(
            result["missing_variables"],
            [
                "SNOWFLAKE_ACCOUNT",
                "SNOWFLAKE_USER",
                "SNOWFLAKE_PASSWORD",
            ],
        )

    def test_reads_credentials_and_connection_settings_from_environment(self):
        environment = {
            "SNOWFLAKE_ACCOUNT": "  account  ",
            "SNOWFLAKE_USER": "  user  ",
            "SNOWFLAKE_PASSWORD": "  password  ",
            "SNOWFLAKE_AUTHENTICATOR": "snowflake",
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
        self.assertEqual(config.authenticator, "snowflake")

    def test_strips_one_duplicated_username_variable_prefix(self):
        environment = {
            "SNOWFLAKE_ACCOUNT": "account",
            "SNOWFLAKE_USER": "SNOWFLAKE_USER=actual-user",
            "SNOWFLAKE_PASSWORD": "password",
        }
        with patch("pipeline.snowflake_writer.load_dotenv"), patch.dict(
            os.environ, environment, clear=True
        ):
            config = SnowflakeConfig.from_env()

        self.assertEqual(config.user, "actual-user")

    def test_config_validation_accepts_single_duplicated_username_prefix(self):
        environment = {
            "SNOWFLAKE_ACCOUNT": "account",
            "SNOWFLAKE_USER": "SNOWFLAKE_USER=actual-user",
            "SNOWFLAKE_AUTHENTICATOR": "externalbrowser",
        }
        with patch("pipeline.snowflake_writer.load_dotenv"), patch.dict(
            os.environ, environment, clear=True
        ):
            result = validate_snowflake_config()

        self.assertEqual(
            result,
            {"is_configured": True, "missing_variables": []},
        )

    def test_rejects_repeated_username_variable_prefix_without_disclosure(self):
        environment = {
            "SNOWFLAKE_ACCOUNT": "account",
            "SNOWFLAKE_USER": "SNOWFLAKE_USER=SNOWFLAKE_USER=private-user",
            "SNOWFLAKE_PASSWORD": "private-password",
        }
        with patch("pipeline.snowflake_writer.load_dotenv"), patch.dict(
            os.environ, environment, clear=True
        ):
            result = validate_snowflake_config()
            with self.assertRaises(SnowflakeConfigurationError) as error:
                SnowflakeConfig.from_env()

        self.assertEqual(
            result,
            {
                "is_configured": False,
                "missing_variables": ["SNOWFLAKE_USER"],
            },
        )
        self.assertNotIn("private-user", str(error.exception))
        self.assertNotIn("private-password", str(error.exception))

    def test_external_browser_authentication_does_not_require_password(self):
        environment = {
            "SNOWFLAKE_ACCOUNT": "account",
            "SNOWFLAKE_USER": "user",
            "SNOWFLAKE_AUTHENTICATOR": "externalbrowser",
            "SNOWFLAKE_WAREHOUSE": "warehouse",
            "SNOWFLAKE_DATABASE": "database",
            "SNOWFLAKE_SCHEMA": "schema",
            "SNOWFLAKE_ROLE": "role",
        }
        with patch.dict(os.environ, environment, clear=True):
            config = SnowflakeConfig.from_env()

        self.assertEqual(config.account, "account")
        self.assertEqual(config.user, "user")
        self.assertIsNone(config.password)
        self.assertEqual(config.authenticator, "externalbrowser")
        self.assertEqual(config.warehouse, "warehouse")
        self.assertEqual(config.database, "database")
        self.assertEqual(config.schema, "schema")
        self.assertEqual(config.role, "role")

    def test_validate_external_browser_config_is_complete_without_password(self):
        environment = {
            "SNOWFLAKE_ACCOUNT": "account",
            "SNOWFLAKE_USER": "user",
            "SNOWFLAKE_AUTHENTICATOR": "externalbrowser",
        }
        with patch("pipeline.snowflake_writer.load_dotenv"), patch.dict(
            os.environ, environment, clear=True
        ):
            result = validate_snowflake_config()

        self.assertEqual(
            result,
            {"is_configured": True, "missing_variables": []},
        )

    def test_rejects_invalid_authenticator(self):
        environment = {
            "SNOWFLAKE_ACCOUNT": "account",
            "SNOWFLAKE_USER": "user",
            "SNOWFLAKE_PASSWORD": "password",
            "SNOWFLAKE_AUTHENTICATOR": "unsafe-authenticator",
        }
        with patch.dict(os.environ, environment, clear=True):
            with self.assertRaises(SnowflakeConfigurationError):
                SnowflakeConfig.from_env()

    def test_requires_credentials_without_disclosing_values(self):
        with patch("pipeline.snowflake_writer.load_dotenv"), patch.dict(
            os.environ, {}, clear=True
        ):
            with self.assertRaises(SnowflakeConfigurationError) as error:
                SnowflakeConfig.from_env()

        self.assertIn("SNOWFLAKE_PASSWORD", str(error.exception))
        self.assertNotIn("secret", str(error.exception))

    def test_rejects_whitespace_only_required_values(self):
        environment = {
            "SNOWFLAKE_ACCOUNT": "account",
            "SNOWFLAKE_USER": "   ",
            "SNOWFLAKE_PASSWORD": "\t",
            "SNOWFLAKE_AUTHENTICATOR": "snowflake",
        }
        with patch("pipeline.snowflake_writer.load_dotenv"), patch.dict(
            os.environ, environment, clear=True
        ):
            with self.assertRaises(SnowflakeConfigurationError) as error:
                SnowflakeConfig.from_env()

        self.assertIn("SNOWFLAKE_USER", str(error.exception))
        self.assertIn("SNOWFLAKE_PASSWORD", str(error.exception))
        self.assertNotIn("account", str(error.exception))
        self.assertNotIn("password", str(error.exception))

    def test_default_database_and_schema_are_used(self):
        with patch.dict(
            os.environ,
            {
                "SNOWFLAKE_ACCOUNT": "account",
                "SNOWFLAKE_USER": "user",
                "SNOWFLAKE_PASSWORD": "password",
            },
            clear=True,
        ):
            config = SnowflakeConfig.from_env()

        self.assertEqual(config.database, "ATMOSYNC_DB")
        self.assertEqual(config.schema, "RAW_DATA")
        self.assertEqual(
            config.fully_qualified_table_name,
            '"ATMOSYNC_DB"."RAW_DATA"."SENSOR_READINGS"',
        )

    def test_custom_database_and_schema_are_used(self):
        with patch.dict(
            os.environ,
            {
                "SNOWFLAKE_ACCOUNT": "account",
                "SNOWFLAKE_USER": "user",
                "SNOWFLAKE_PASSWORD": "password",
                "SNOWFLAKE_DATABASE": "CUSTOM_DB",
                "SNOWFLAKE_SCHEMA": "CUSTOM_SCHEMA",
            },
            clear=True,
        ):
            config = SnowflakeConfig.from_env()

        self.assertEqual(
            config.fully_qualified_table_name,
            '"CUSTOM_DB"."CUSTOM_SCHEMA"."SENSOR_READINGS"',
        )

    def test_rejects_invalid_database_and_schema_identifiers(self):
        invalid_values = (
            ("SNOWFLAKE_DATABASE", "DB; DROP TABLE users"),
            ("SNOWFLAKE_SCHEMA", "RAW-DATA"),
            ("SNOWFLAKE_SCHEMA", "123_SCHEMA"),
            ("SNOWFLAKE_SCHEMA", "   "),
        )
        for variable, value in invalid_values:
            environment = {
                "SNOWFLAKE_ACCOUNT": "account",
                "SNOWFLAKE_USER": "user",
                "SNOWFLAKE_PASSWORD": "password",
                variable: value,
            }
            with self.subTest(variable=variable, value=value):
                with patch.dict(os.environ, environment, clear=True):
                    with self.assertRaises(SnowflakeConfigurationError):
                        SnowflakeConfig.from_env()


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
    def test_external_browser_health_check_passes_authenticator_to_connector(
        self,
        connect_mock,
    ):
        connection = MagicMock()
        cursor = MagicMock()
        connection.cursor.return_value = cursor
        connect_mock.return_value = connection
        config = SnowflakeConfig(
            account="account",
            user="user",
            password=None,
            authenticator="externalbrowser",
        )
        writer = SnowflakeWriter(config)

        self.assertTrue(writer.health_check())

        cursor.execute.assert_called_once_with("SELECT 1")
        connect_mock.assert_called_once_with(
            account="account",
            user="user",
            authenticator="externalbrowser",
            warehouse="ATMOSYNC_WH",
            database="ATMOSYNC_DB",
            schema="RAW_DATA",
            role="SYSADMIN",
            autocommit=True,
        )
        self.assertNotIn("password", connect_mock.call_args.kwargs)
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
        diagnostics = writer.health_check_diagnostics
        self.assertTrue(diagnostics["configuration_loaded"])
        self.assertEqual(diagnostics["stage"], "connection_initialization")
        self.assertIn("RuntimeError", diagnostics["exception_type"])
        self.assertEqual(
            diagnostics["sanitized_message"],
            "connection failed",
        )
        writer.close()

    @patch("pipeline.snowflake_writer.snowflake.connector.connect")
    def test_health_check_records_select_failure_without_secret_values(
        self,
        connect_mock,
    ):
        connection = MagicMock()
        cursor = MagicMock()
        cursor.execute.side_effect = RuntimeError(
            "SELECT failed for account account user user password secret "
            "https://account.snowflakecomputing.com"
        )
        connection.cursor.return_value = cursor
        connect_mock.return_value = connection
        writer = SnowflakeWriter(self.config)

        self.assertFalse(writer.health_check())

        diagnostics = writer.health_check_diagnostics
        self.assertTrue(diagnostics["configuration_loaded"])
        self.assertEqual(diagnostics["stage"], "select_1")
        self.assertIn("RuntimeError", diagnostics["exception_type"])
        message = diagnostics["sanitized_message"]
        self.assertNotIn("account", message.lower().replace("account.", ""))
        self.assertNotIn("secret", message.lower())
        self.assertNotIn("snowflakecomputing.com", message.lower())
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
        self.assertIn(
            '"ATMOSYNC_DB"."RAW_DATA"."SENSOR_READINGS"',
            sql,
        )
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
    def test_inserts_into_custom_database_and_schema(self, connect_mock):
        connection = MagicMock()
        cursor = MagicMock()
        connection.cursor.return_value = cursor
        connect_mock.return_value = connection
        config = SnowflakeConfig(
            account="account",
            user="user",
            password="secret",
            database="CUSTOM_DB",
            schema="CUSTOM_SCHEMA",
        )
        writer = SnowflakeWriter(config)

        writer.insert_reading(self.reading)

        sql, parameters = cursor.execute.call_args.args
        self.assertIn(
            '"CUSTOM_DB"."CUSTOM_SCHEMA"."SENSOR_READINGS"',
            sql,
        )
        self.assertNotIn("ATMOSYNC_DB.RAW_DATA.SENSOR_READINGS", sql)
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

        writer.close()

    @patch("pipeline.snowflake_writer.snowflake.connector.connect")
    def test_event_id_uses_idempotent_merge_and_persists_event_fields(
        self,
        connect_mock,
    ):
        connection = MagicMock()
        cursor = MagicMock()
        connection.cursor.return_value = cursor
        connect_mock.return_value = connection
        writer = SnowflakeWriter(self.config)
        event = {
            **self.reading,
            "timestamp": "2026-11-23T21:32:27.431+00:00",
            "event_id": "123e4567-e89b-42d3-a456-426614174000",
            "product": "DEMO-PRODUCT-001",
            "source": "simulation",
        }

        writer.insert_reading(event)
        writer.insert_reading(event)

        self.assertEqual(cursor.execute.call_count, 2)
        sql, parameters = cursor.execute.call_args.args
        self.assertIn("MERGE INTO", sql)
        self.assertIn("ON target.EVENT_ID = source.EVENT_ID", sql)
        self.assertIn("WHEN NOT MATCHED THEN INSERT", sql)
        self.assertEqual(
            parameters,
            (
                "123e4567-e89b-42d3-a456-426614174000",
                "CONTAINER-001",
                datetime(2026, 11, 23, 21, 32, 27, 431000),
                4.82,
                72.16,
                0.21,
                "DEMO-PRODUCT-001",
                "simulation",
            ),
        )
        writer.close()

    @patch("pipeline.snowflake_writer.snowflake.connector.connect")
    def test_normalizes_offset_aware_timestamp_to_utc_before_storage(
        self,
        connect_mock,
    ):
        connection = MagicMock()
        cursor = MagicMock()
        connection.cursor.return_value = cursor
        connect_mock.return_value = connection
        writer = SnowflakeWriter(self.config)
        reading = {
            **self.reading,
            "timestamp": "2026-11-23T21:32:27.431+05:30",
        }

        writer.insert_reading(reading)

        _, parameters = cursor.execute.call_args.args
        self.assertEqual(
            parameters[1],
            datetime(2026, 11, 23, 16, 2, 27, 431000),
        )
        writer.close()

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
        connect_mock.side_effect = RuntimeError(
            "user=test-user password=test-password "
            "https://test-account.snowflakecomputing.com SAML failure"
        )
        writer = SnowflakeWriter(self.config)

        with self.assertRaises(SnowflakeWriterError) as error:
            writer.insert_reading(self.reading)

        message = str(error.exception)
        self.assertIn("SAML failure", message)
        self.assertNotIn(self.config.account, message)
        self.assertNotIn(self.config.user, message)
        self.assertNotIn(self.config.password, message)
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
