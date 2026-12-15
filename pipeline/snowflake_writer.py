"""Write validated sensor readings to Snowflake."""

import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone

import snowflake.connector
from dotenv import load_dotenv

from pipeline.data_validator import validate_sensor_event, validate_sensor_reading


logger = logging.getLogger(__name__)
REQUIRED_ENV_VARS = (
    "SNOWFLAKE_ACCOUNT",
    "SNOWFLAKE_USER",
)
PASSWORD_AUTHENTICATOR = "snowflake"
EXTERNAL_BROWSER_AUTHENTICATOR = "externalbrowser"
SNOWFLAKE_USER_PREFIX = "SNOWFLAKE_USER="
DEFAULT_DATABASE = "ATMOSYNC_DB"
DEFAULT_SCHEMA = "RAW_DATA"
SENSOR_READINGS_TABLE = "SENSOR_READINGS"
IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*$")
MAX_IDENTIFIER_LENGTH = 255


def sanitize_connector_error(error, sensitive_values=()):
    """Return a short, sanitized connector error message."""
    message = str(error).replace("\n", " ").strip()
    if not message:
        message = "No error message was provided."

    for value in sensitive_values:
        if value:
            message = message.replace(str(value), "[REDACTED]")

    message = re.sub(
        r"(?i)\b(password|username|user|account)\s*[=:]\s*[^\s,;]+",
        r"\1=[REDACTED]",
        message,
    )
    message = re.sub(
        r"(?i)[a-z][a-z0-9+.-]*://[^\s]+",
        "[REDACTED_URL]",
        message,
    )
    message = re.sub(
        r"(?i)\b[\w.-]+\.snowflakecomputing\.com\b",
        "[REDACTED_HOST]",
        message,
    )
    message = re.sub(r"\s+", " ", message).strip()
    if len(message) > 300:
        message = message[:297] + "..."
    return message


def _normalize_snowflake_user(value):
    """Remove one accidentally repeated variable name from the username value."""
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if value.startswith(SNOWFLAKE_USER_PREFIX):
        value = value[len(SNOWFLAKE_USER_PREFIX):].strip()
        if value.startswith(SNOWFLAKE_USER_PREFIX):
            return ""
    return value


def validate_snowflake_config():
    """Return whether required Snowflake settings are present and missing names."""
    load_dotenv()
    authenticator = os.environ.get(
        "SNOWFLAKE_AUTHENTICATOR", PASSWORD_AUTHENTICATOR
    ).strip().lower()
    required_names = list(REQUIRED_ENV_VARS)
    if authenticator != EXTERNAL_BROWSER_AUTHENTICATOR:
        required_names.append("SNOWFLAKE_PASSWORD")
    missing_variables = [
        name for name in required_names
        if not (
            _normalize_snowflake_user(os.environ.get(name, ""))
            if name == "SNOWFLAKE_USER"
            else os.environ.get(name, "").strip()
        )
    ]
    return {
        "is_configured": not missing_variables,
        "missing_variables": missing_variables,
    }


class SnowflakeConfigurationError(ValueError):
    """Raised when required Snowflake environment settings are missing."""


class SnowflakeWriterError(RuntimeError):
    """Raised when a sensor reading cannot be written to Snowflake."""


def validate_identifier(name, value):
    """Validate a Snowflake SQL identifier and return it unchanged."""
    if not isinstance(value, str):
        raise SnowflakeConfigurationError(
            "{} must be a non-empty identifier.".format(name)
        )

    value = value.strip()
    if (
        not value
        or len(value) > MAX_IDENTIFIER_LENGTH
        or IDENTIFIER_PATTERN.fullmatch(value) is None
    ):
        raise SnowflakeConfigurationError(
            "Invalid Snowflake {} identifier.".format(name)
        )
    return value


def quote_identifier(value):
    """Quote a validated Snowflake identifier safely for SQL."""
    return '"{}"'.format(value.replace('"', '""'))


@dataclass(frozen=True)
class SnowflakeConfig:
    account: str
    user: str
    password: str = None
    authenticator: str = PASSWORD_AUTHENTICATOR
    warehouse: str = "ATMOSYNC_WH"
    database: str = DEFAULT_DATABASE
    schema: str = DEFAULT_SCHEMA
    role: str = "SYSADMIN"

    def __post_init__(self):
        for name in ("account", "user"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise SnowflakeConfigurationError(
                    "Missing required Snowflake configuration: " + name
                )
            object.__setattr__(self, name, value.strip())

        authenticator = str(self.authenticator).strip().lower()
        if authenticator not in (
            PASSWORD_AUTHENTICATOR,
            EXTERNAL_BROWSER_AUTHENTICATOR,
        ):
            raise SnowflakeConfigurationError(
                "Invalid Snowflake authenticator configuration."
            )
        object.__setattr__(self, "authenticator", authenticator)

        if authenticator == PASSWORD_AUTHENTICATOR:
            if not isinstance(self.password, str) or not self.password.strip():
                raise SnowflakeConfigurationError(
                    "Missing required Snowflake configuration: SNOWFLAKE_PASSWORD"
                )
            object.__setattr__(self, "password", self.password.strip())
        else:
            object.__setattr__(self, "password", None)

        for name in ("warehouse", "database", "schema", "role"):
            value = validate_identifier(name, getattr(self, name))
            object.__setattr__(self, name, value)

    @property
    def fully_qualified_table_name(self):
        """Return a safely quoted database/schema/table target."""
        return ".".join(
            (
                quote_identifier(self.database),
                quote_identifier(self.schema),
                quote_identifier(SENSOR_READINGS_TABLE),
            )
        )

    @classmethod
    def from_env(cls):
        """Build connection settings from environment variables."""
        load_dotenv()
        authenticator = os.environ.get(
            "SNOWFLAKE_AUTHENTICATOR", PASSWORD_AUTHENTICATOR
        ).strip().lower()
        required_names = list(REQUIRED_ENV_VARS)
        if authenticator != EXTERNAL_BROWSER_AUTHENTICATOR:
            required_names.append("SNOWFLAKE_PASSWORD")
        user = _normalize_snowflake_user(os.environ.get("SNOWFLAKE_USER", ""))
        missing = [
            name for name in required_names
            if not (
                user
                if name == "SNOWFLAKE_USER"
                else os.environ.get(name, "").strip()
            )
        ]
        if missing:
            raise SnowflakeConfigurationError(
                "Missing required Snowflake environment variables: "
                + ", ".join(missing)
            )
        if authenticator not in (
            PASSWORD_AUTHENTICATOR,
            EXTERNAL_BROWSER_AUTHENTICATOR,
        ):
            raise SnowflakeConfigurationError(
                "Invalid Snowflake authenticator configuration."
            )

        def optional_identifier(name, default):
            value = os.environ.get(name)
            if value is None:
                return default
            return validate_identifier(name.replace("SNOWFLAKE_", "").lower(), value)

        return cls(
            account=os.environ["SNOWFLAKE_ACCOUNT"].strip(),
            user=user,
            password=(
                os.environ.get("SNOWFLAKE_PASSWORD", "").strip()
                if authenticator == PASSWORD_AUTHENTICATOR
                else None
            ),
            authenticator=authenticator,
            warehouse=optional_identifier(
                "SNOWFLAKE_WAREHOUSE", "ATMOSYNC_WH"
            ),
            database=optional_identifier(
                "SNOWFLAKE_DATABASE", DEFAULT_DATABASE
            ),
            schema=optional_identifier(
                "SNOWFLAKE_SCHEMA", DEFAULT_SCHEMA
            ),
            role=optional_identifier("SNOWFLAKE_ROLE", "SYSADMIN"),
        )


class SnowflakeWriter:
    """Reuse one Snowflake connection to persist validated sensor readings."""

    def __init__(self, config=None):
        self._config = config if config is not None else SnowflakeConfig.from_env()
        self._connection = None
        self._closed = False
        self.health_check_diagnostics = {
            "configuration_loaded": True,
            "stage": "not_run",
            "exception_type": None,
            "sanitized_message": None,
        }

    def health_check(self):
        """Return whether the Snowflake connection responds to a read-only query."""
        if self._closed:
            return False

        cursor = None
        is_healthy = False
        sensitive_values = (
            getattr(self._config, "account", None),
            getattr(self._config, "user", None),
            getattr(self._config, "password", None),
        )
        self.health_check_diagnostics = {
            "configuration_loaded": True,
            "stage": "connection_initialization",
            "exception_type": None,
            "sanitized_message": None,
        }
        try:
            cursor = self._get_connection().cursor()
            self.health_check_diagnostics["stage"] = "select_1"
            cursor.execute("SELECT 1")
            is_healthy = True
        except Exception as error:
            self.health_check_diagnostics["exception_type"] = (
                error.__class__.__module__
                + "."
                + error.__class__.__qualname__
            )
            self.health_check_diagnostics["sanitized_message"] = (
                sanitize_connector_error(error, sensitive_values)
            )
            logger.warning("Snowflake health check failed.")
            self._discard_connection()
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception as error:
                    self.health_check_diagnostics["stage"] = (
                        "health_check_cursor_close"
                    )
                    self.health_check_diagnostics["exception_type"] = (
                        error.__class__.__module__
                        + "."
                        + error.__class__.__qualname__
                    )
                    self.health_check_diagnostics["sanitized_message"] = (
                        sanitize_connector_error(error, sensitive_values)
                    )
                    logger.warning("Could not close the Snowflake health-check cursor.")
                    self._discard_connection()
                    is_healthy = False

        return is_healthy

    def insert_reading(self, reading):
        """Persist a reading; canonical events use an event_id-based MERGE."""
        has_event_id = isinstance(reading, dict) and "event_id" in reading
        validation = (
            validate_sensor_event(reading)
            if has_event_id
            else validate_sensor_reading(reading)
        )
        if not validation["is_valid"]:
            raise SnowflakeWriterError(
                "Invalid sensor reading: " + "; ".join(validation["errors"])
            )
        if self._closed:
            raise SnowflakeWriterError("Snowflake writer is closed.")

        timestamp = datetime.fromisoformat(reading["timestamp"])
        if timestamp.utcoffset() is not None:
            timestamp = timestamp.astimezone(timezone.utc).replace(tzinfo=None)

        cursor = None
        try:
            cursor = self._get_connection().cursor()
            if has_event_id:
                cursor.execute(
                    """
MERGE INTO {} AS target
USING (
    SELECT %s AS EVENT_ID, %s AS CONTAINER_ID, %s AS TIMESTAMP,
           %s AS TEMPERATURE, %s AS HUMIDITY, %s AS VIBRATION,
           %s AS PRODUCT, %s AS SOURCE
) AS source
ON target.EVENT_ID = source.EVENT_ID
WHEN NOT MATCHED THEN INSERT (
    EVENT_ID, CONTAINER_ID, TIMESTAMP, TEMPERATURE, HUMIDITY, VIBRATION,
    PRODUCT, SOURCE
) VALUES (
    source.EVENT_ID, source.CONTAINER_ID, source.TIMESTAMP,
    source.TEMPERATURE, source.HUMIDITY, source.VIBRATION,
    source.PRODUCT, source.SOURCE
)
""".format(
                        self._config.fully_qualified_table_name
                    ),
                    (
                        reading["event_id"],
                        reading["container_id"],
                        timestamp,
                        reading["temperature"],
                        reading["humidity"],
                        reading["vibration"],
                        reading["product"],
                        reading["source"],
                    ),
                )
            else:
                cursor.execute(
                    """
INSERT INTO {}
    (CONTAINER_ID, TIMESTAMP, TEMPERATURE, HUMIDITY, VIBRATION)
VALUES (%s, %s, %s, %s, %s)
""".format(
                        self._config.fully_qualified_table_name
                    ),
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
            safe_message = sanitize_connector_error(
                error,
                (
                    self._config.account,
                    self._config.user,
                    self._config.password,
                ),
            )
            raise SnowflakeWriterError(
                "Snowflake insert failed: " + safe_message
            ) from error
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
            connection_settings = {
                "account": self._config.account,
                "user": self._config.user,
                "warehouse": self._config.warehouse,
                "database": self._config.database,
                "schema": self._config.schema,
                "role": self._config.role,
                "autocommit": True,
            }
            if self._config.authenticator == EXTERNAL_BROWSER_AUTHENTICATOR:
                connection_settings["authenticator"] = (
                    EXTERNAL_BROWSER_AUTHENTICATOR
                )
            else:
                connection_settings["password"] = self._config.password
            self._connection = snowflake.connector.connect(
                **connection_settings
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
