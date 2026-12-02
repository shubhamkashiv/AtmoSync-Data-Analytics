"""Write validated sensor readings to Snowflake."""

import logging
import os
from dataclasses import dataclass
from datetime import datetime

import snowflake.connector
from dotenv import load_dotenv

from pipeline.data_validator import validate_sensor_reading


logger = logging.getLogger(__name__)
INSERT_SQL = """
INSERT INTO ATMOSYNC_DB.RAW_DATA.SENSOR_READINGS
    (CONTAINER_ID, TIMESTAMP, TEMPERATURE, HUMIDITY, VIBRATION)
VALUES (%s, %s, %s, %s, %s)
"""
REQUIRED_ENV_VARS = (
    "SNOWFLAKE_ACCOUNT",
    "SNOWFLAKE_USER",
    "SNOWFLAKE_PASSWORD",
)


def validate_snowflake_config():
    """Return whether required Snowflake settings are present and missing names."""
    load_dotenv()
    missing_variables = [
        name for name in REQUIRED_ENV_VARS if not os.environ.get(name, "").strip()
    ]
    return {
        "is_configured": not missing_variables,
        "missing_variables": missing_variables,
    }


class SnowflakeConfigurationError(ValueError):
    """Raised when required Snowflake environment settings are missing."""


class SnowflakeWriterError(RuntimeError):
    """Raised when a sensor reading cannot be written to Snowflake."""


@dataclass(frozen=True)
class SnowflakeConfig:
    account: str
    user: str
    password: str
    warehouse: str = "ATMOSYNC_WH"
    database: str = "ATMOSYNC_DB"
    schema: str = "RAW_DATA"
    role: str = "SYSADMIN"

    @classmethod
    def from_env(cls):
        """Build connection settings from environment variables."""
        load_dotenv()
        missing = [name for name in REQUIRED_ENV_VARS if not os.environ.get(name)]
        if missing:
            raise SnowflakeConfigurationError(
                "Missing required Snowflake environment variables: "
                + ", ".join(missing)
            )

        return cls(
            account=os.environ["SNOWFLAKE_ACCOUNT"],
            user=os.environ["SNOWFLAKE_USER"],
            password=os.environ["SNOWFLAKE_PASSWORD"],
            warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE", "ATMOSYNC_WH"),
            database=os.environ.get("SNOWFLAKE_DATABASE", "ATMOSYNC_DB"),
            schema=os.environ.get("SNOWFLAKE_SCHEMA", "RAW_DATA"),
            role=os.environ.get("SNOWFLAKE_ROLE", "SYSADMIN"),
        )


class SnowflakeWriter:
    """Reuse one Snowflake connection to persist validated sensor readings."""

    def __init__(self, config=None):
        self._config = config if config is not None else SnowflakeConfig.from_env()
        self._connection = None
        self._closed = False

    def health_check(self):
        """Return whether the Snowflake connection responds to a read-only query."""
        if self._closed:
            return False

        cursor = None
        is_healthy = False
        try:
            cursor = self._get_connection().cursor()
            cursor.execute("SELECT 1")
            is_healthy = True
        except Exception:
            logger.warning("Snowflake health check failed.")
            self._discard_connection()
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    logger.warning("Could not close the Snowflake health-check cursor.")
                    self._discard_connection()
                    is_healthy = False

        return is_healthy

    def insert_reading(self, reading):
        """Validate and insert one sensor reading."""
        validation = validate_sensor_reading(reading)
        if not validation["is_valid"]:
            raise SnowflakeWriterError(
                "Invalid sensor reading: " + "; ".join(validation["errors"])
            )
        if self._closed:
            raise SnowflakeWriterError("Snowflake writer is closed.")

        timestamp = datetime.fromisoformat(reading["timestamp"])
        if timestamp.utcoffset() is not None:
            timestamp = timestamp.replace(tzinfo=None)

        cursor = None
        try:
            cursor = self._get_connection().cursor()
            cursor.execute(
                INSERT_SQL,
                (
                    reading["container_id"],
                    timestamp,
                    reading["temperature"],
                    reading["humidity"],
                    reading["vibration"],
                ),
            )
        except Exception as error:
            self._discard_connection()
            raise SnowflakeWriterError("Snowflake insert failed.") from error
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception as error:
                    self._discard_connection()
                    raise SnowflakeWriterError(
                        "Could not close the Snowflake cursor."
                    ) from error

    def close(self):
        """Close the shared Snowflake connection, if it was opened."""
        if self._closed:
            return
        self._closed = True
        connection = self._connection
        self._connection = None
        if connection is not None:
            try:
                connection.close()
            except Exception as error:
                raise SnowflakeWriterError(
                    "Could not close the Snowflake connection."
                ) from error

    def _get_connection(self):
        if self._connection is None:
            self._connection = snowflake.connector.connect(
                account=self._config.account,
                user=self._config.user,
                password=self._config.password,
                warehouse=self._config.warehouse,
                database=self._config.database,
                schema=self._config.schema,
                role=self._config.role,
                autocommit=True,
            )
        return self._connection

    def _discard_connection(self):
        connection = self._connection
        self._connection = None
        if connection is not None:
            try:
                connection.close()
            except Exception:
                logger.warning("Failed to close a Snowflake connection after an error.")
