"""Standalone Snowflake connection verification for AtmoSync."""

from pipeline.snowflake_writer import (
    SnowflakeConfigurationError,
    SnowflakeWriter,
    SnowflakeWriterError,
    validate_snowflake_config,
)


def check_snowflake_connection() -> int:
    """Validate configuration and run the existing Snowflake health check."""
    configuration = validate_snowflake_config()
    if not configuration["is_configured"]:
        missing_variables = configuration["missing_variables"]
        print(
            "FAIL: Missing required Snowflake environment variables: "
            + ", ".join(missing_variables)
        )
        return 1

    writer = None
    result = 1
    try:
        writer = SnowflakeWriter()
        if writer.health_check():
            print("PASS: Snowflake connection health check succeeded.")
            result = 0
        else:
            diagnostics = writer.health_check_diagnostics
            print(
                "FAIL: Snowflake connection health check failed "
                "(configuration loaded={}; stage={}; exception_type={}; "
                "message={}).".format(
                    diagnostics["configuration_loaded"],
                    diagnostics["stage"],
                    diagnostics["exception_type"] or "None",
                    diagnostics["sanitized_message"] or "No error message.",
                )
            )
    except SnowflakeConfigurationError as error:
        print("FAIL: Invalid Snowflake configuration: {}".format(error))
        result = 1
    except SnowflakeWriterError as error:
        print("FAIL: Could not use the Snowflake writer: {}".format(error))
        result = 1
    finally:
        if writer is not None:
            try:
                writer.close()
            except SnowflakeWriterError as error:
                print("FAIL: Could not close the Snowflake writer: {}".format(error))
                result = 1

    return result


def main() -> int:
    return check_snowflake_connection()


if __name__ == "__main__":
    raise SystemExit(main())
