"""Validate the public deployment env file without printing secret values."""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path


DOMAIN_PATTERN = re.compile(
    r"(?=.{1,253}\Z)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
    r"[A-Za-z]{2,63}\Z"
)
REQUIRED = (
    "SUPERSET_DOMAIN",
    "SUPERSET_META_DB",
    "SUPERSET_META_USER",
    "SUPERSET_META_PASSWORD",
    "SUPERSET_SECRET_KEY",
    "SUPERSET_ADMIN_USERNAME",
    "SUPERSET_ADMIN_PASSWORD",
    "SUPERSET_ADMIN_FIRSTNAME",
    "SUPERSET_ADMIN_LASTNAME",
    "SUPERSET_ADMIN_EMAIL",
    "SUPERSET_PORT",
    "SNOWFLAKE_ACCOUNT",
    "SNOWFLAKE_USERNAME",
    "SNOWFLAKE_PASSWORD",
    "SNOWFLAKE_ROLE",
    "SNOWFLAKE_WAREHOUSE",
    "SNOWFLAKE_DATABASE",
    "SNOWFLAKE_SCHEMA",
)
SECRET_KEYS = (
    "SUPERSET_META_PASSWORD",
    "SUPERSET_SECRET_KEY",
    "SUPERSET_ADMIN_PASSWORD",
    "SNOWFLAKE_PASSWORD",
)
SNOWFLAKE_KEYS = (
    "SNOWFLAKE_ACCOUNT",
    "SNOWFLAKE_USERNAME",
    "SNOWFLAKE_PASSWORD",
    "SNOWFLAKE_ROLE",
    "SNOWFLAKE_WAREHOUSE",
    "SNOWFLAKE_DATABASE",
    "SNOWFLAKE_SCHEMA",
)


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, separator, raw_value = line.partition("=")
        if not separator or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"Invalid environment setting on line {line_number}")
        try:
            parts = shlex.split(raw_value, comments=True, posix=True)
        except ValueError as error:
            raise ValueError(f"Invalid quoting for {key} on line {line_number}") from error
        if len(parts) > 1:
            raise ValueError(
                f"Quote values containing spaces in {key} on line {line_number}"
            )
        value = parts[0] if parts else ""
        # Compose env files use $$ for a literal dollar sign in interpolated values.
        values[key] = value.replace("$$", "$")
    return values


def validate(values: dict[str, str]) -> None:
    missing = [key for key in REQUIRED if not values.get(key, "").strip()]
    if missing:
        raise ValueError("Set required settings: " + ", ".join(missing))

    placeholders = [
        key
        for key in REQUIRED
        if "REPLACE_WITH" in values[key].upper()
        or values[key].strip().upper().startswith("CHANGE_ME")
    ]
    if placeholders:
        raise ValueError("Replace template values for: " + ", ".join(placeholders))

    domain = values["SUPERSET_DOMAIN"].strip()
    if not DOMAIN_PATTERN.fullmatch(domain) or "example.com" in domain.lower():
        raise ValueError(
            "SUPERSET_DOMAIN must be a real fully qualified DNS name, without a scheme or path"
        )

    admin_email = values["SUPERSET_ADMIN_EMAIL"].strip()
    if "@" not in admin_email or admin_email.lower().endswith("@example.com"):
        raise ValueError("Set a real SUPERSET_ADMIN_EMAIL")

    if len(values["SUPERSET_SECRET_KEY"]) < 42:
        raise ValueError("SUPERSET_SECRET_KEY must be at least 42 characters")
    if len(values["SUPERSET_META_PASSWORD"]) < 16:
        raise ValueError("SUPERSET_META_PASSWORD must be at least 16 characters")
    if len(values["SUPERSET_ADMIN_PASSWORD"]) < 16:
        raise ValueError("SUPERSET_ADMIN_PASSWORD must be at least 16 characters")
    if len(set(values[key] for key in SECRET_KEYS)) != len(SECRET_KEYS):
        raise ValueError("Use a different secret for each configured credential")

    try:
        port = int(values["SUPERSET_PORT"])
    except ValueError as error:
        raise ValueError("SUPERSET_PORT must be a number") from error
    if not 1024 <= port <= 65535:
        raise ValueError("SUPERSET_PORT must be between 1024 and 65535")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("validate", "domain", "payload"))
    parser.add_argument("env_file", type=Path)
    args = parser.parse_args()

    try:
        values = parse_env_file(args.env_file)
        validate(values)
        if args.action == "validate":
            print("Public deployment environment is valid.")
        elif args.action == "domain":
            print(values["SUPERSET_DOMAIN"])
        else:
            print(json.dumps({"snowflake": {key.removeprefix("SNOWFLAKE_").lower(): values[key] for key in SNOWFLAKE_KEYS}}))
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
