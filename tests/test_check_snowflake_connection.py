import unittest
from unittest.mock import MagicMock, patch

from pipeline import check_snowflake_connection
from pipeline.snowflake_writer import (
    SnowflakeConfigurationError,
    SnowflakeWriterError,
)


class SnowflakeConnectionCheckTests(unittest.TestCase):
    @patch("pipeline.check_snowflake_connection.validate_snowflake_config")
    @patch("pipeline.check_snowflake_connection.SnowflakeWriter")
    def test_missing_configuration_prints_names_only(
        self,
        writer_mock,
        validate_config_mock,
    ):
        validate_config_mock.return_value = {
            "is_configured": False,
            "missing_variables": [
                "SNOWFLAKE_ACCOUNT",
                "SNOWFLAKE_PASSWORD",
            ],
        }

        with patch("builtins.print") as print_mock:
            result = check_snowflake_connection.check_snowflake_connection()

        self.assertEqual(result, 1)
        writer_mock.assert_not_called()
        output = " ".join(str(arg) for arg in print_mock.call_args.args)
        self.assertIn("SNOWFLAKE_ACCOUNT", output)
        self.assertIn("SNOWFLAKE_PASSWORD", output)

    @patch("pipeline.check_snowflake_connection.validate_snowflake_config")
    @patch("pipeline.check_snowflake_connection.SnowflakeWriter")
    def test_health_check_passes_and_closes_writer(
        self,
        writer_mock,
        validate_config_mock,
    ):
        validate_config_mock.return_value = {
            "is_configured": True,
            "missing_variables": [],
        }
        writer = MagicMock()
        writer.health_check.return_value = True
        writer_mock.return_value = writer

        with patch("builtins.print") as print_mock:
            result = check_snowflake_connection.check_snowflake_connection()

        self.assertEqual(result, 0)
        writer.health_check.assert_called_once_with()
        writer.close.assert_called_once_with()
        output = " ".join(str(arg) for arg in print_mock.call_args.args)
        self.assertIn("PASS", output)

    @patch("pipeline.check_snowflake_connection.validate_snowflake_config")
    @patch("pipeline.check_snowflake_connection.SnowflakeWriter")
    def test_health_check_failure_is_reported_and_writer_is_closed(
        self,
        writer_mock,
        validate_config_mock,
    ):
        validate_config_mock.return_value = {
            "is_configured": True,
            "missing_variables": [],
        }
        writer = MagicMock()
        writer.health_check.return_value = False
        writer.health_check_diagnostics = {
            "configuration_loaded": True,
            "stage": "connection_initialization",
            "exception_type": "snowflake.connector.errors.DatabaseError",
            "sanitized_message": "Incorrect username or password was specified.",
        }
        writer_mock.return_value = writer

        with patch("builtins.print") as print_mock:
            result = check_snowflake_connection.check_snowflake_connection()

        self.assertEqual(result, 1)
        writer.close.assert_called_once_with()
        output = " ".join(str(arg) for arg in print_mock.call_args.args)
        self.assertIn("FAIL", output)
        self.assertIn("configuration loaded=True", output)
        self.assertIn("stage=connection_initialization", output)
        self.assertIn("exception_type=snowflake.connector.errors.DatabaseError", output)
        self.assertIn("Incorrect username or password", output)

    @patch("pipeline.check_snowflake_connection.validate_snowflake_config")
    @patch("pipeline.check_snowflake_connection.SnowflakeWriter")
    def test_configuration_error_is_safe_and_no_connection_is_used(
        self,
        writer_mock,
        validate_config_mock,
    ):
        validate_config_mock.return_value = {
            "is_configured": True,
            "missing_variables": [],
        }
        writer_mock.side_effect = SnowflakeConfigurationError(
            "Invalid Snowflake database identifier."
        )

        with patch("builtins.print") as print_mock:
            result = check_snowflake_connection.check_snowflake_connection()

        self.assertEqual(result, 1)
        output = " ".join(str(arg) for arg in print_mock.call_args.args)
        self.assertIn("FAIL", output)
        self.assertIn("database identifier", output)

    @patch("pipeline.check_snowflake_connection.validate_snowflake_config")
    @patch("pipeline.check_snowflake_connection.SnowflakeWriter")
    def test_close_failure_changes_result_to_fail(
        self,
        writer_mock,
        validate_config_mock,
    ):
        validate_config_mock.return_value = {
            "is_configured": True,
            "missing_variables": [],
        }
        writer = MagicMock()
        writer.health_check.return_value = True
        writer.close.side_effect = SnowflakeWriterError(
            "Could not close the Snowflake connection."
        )
        writer_mock.return_value = writer

        with patch("builtins.print") as print_mock:
            result = check_snowflake_connection.check_snowflake_connection()

        self.assertEqual(result, 1)
        writer.close.assert_called_once_with()
        output = " ".join(str(arg) for arg in print_mock.call_args.args)
        self.assertIn("FAIL", output)


if __name__ == "__main__":
    unittest.main()
