from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from public_env import parse_env_file, validate  # noqa: E402


def valid_values() -> dict[str, str]:
    return {
        "SUPERSET_DOMAIN": "analytics.atmosync.test",
        "SUPERSET_META_DB": "superset",
        "SUPERSET_META_USER": "superset",
        "SUPERSET_META_PASSWORD": "meta-secret-for-test-only-01",
        "SUPERSET_SECRET_KEY": "secret-key-for-tests-only-0123456789abcdef0123456789",
        "SUPERSET_ADMIN_USERNAME": "viewer-admin",
        "SUPERSET_ADMIN_PASSWORD": "admin-secret-for-test-only-01",
        "SUPERSET_ADMIN_FIRSTNAME": "Rushi",
        "SUPERSET_ADMIN_LASTNAME": "Reddy",
        "SUPERSET_ADMIN_EMAIL": "admin@atmosync.test",
        "SUPERSET_PORT": "8091",
        "SNOWFLAKE_ACCOUNT": "account-name",
        "SNOWFLAKE_USERNAME": "readonly-user",
        "SNOWFLAKE_PASSWORD": "snowflake-secret-for-test-only-01",
        "SNOWFLAKE_ROLE": "READONLY_ROLE",
        "SNOWFLAKE_WAREHOUSE": "COMPUTE_WH",
        "SNOWFLAKE_DATABASE": "ANALYTICS_DB",
        "SNOWFLAKE_SCHEMA": "ANALYTICS",
    }


class PublicEnvironmentTests(unittest.TestCase):
    def test_accepts_complete_public_environment(self) -> None:
        validate(valid_values())

    def test_rejects_example_domain(self) -> None:
        values = valid_values()
        values["SUPERSET_DOMAIN"] = "analytics.example.com"
        with self.assertRaisesRegex(ValueError, "fully qualified DNS name"):
            validate(values)

    def test_rejects_reused_secrets(self) -> None:
        values = valid_values()
        values["SUPERSET_ADMIN_PASSWORD"] = values["SUPERSET_META_PASSWORD"]
        with self.assertRaisesRegex(ValueError, "different secret"):
            validate(values)

    def test_rejects_short_metadata_database_password(self) -> None:
        values = valid_values()
        values["SUPERSET_META_PASSWORD"] = "short"
        with self.assertRaisesRegex(ValueError, "SUPERSET_META_PASSWORD"):
            validate(values)

    def test_rejects_template_values(self) -> None:
        values = valid_values()
        values["SNOWFLAKE_PASSWORD"] = "REPLACE_WITH_SNOWFLAKE_PASSWORD"
        with self.assertRaisesRegex(ValueError, "SNOWFLAKE_PASSWORD"):
            validate(values)

    def test_reads_quoted_values_without_shell_evaluation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env.public"
            env_path.write_text(
                'SUPERSET_ADMIN_EMAIL="dashboard admin@atmosync.test"\n'
                "SUPERSET_ADMIN_PASSWORD=ab$$cd # comment\n",
                encoding="utf-8",
            )
            parsed = parse_env_file(env_path)
        self.assertEqual(parsed["SUPERSET_ADMIN_EMAIL"], "dashboard admin@atmosync.test")
        self.assertEqual(parsed["SUPERSET_ADMIN_PASSWORD"], "ab$cd")


if __name__ == "__main__":
    unittest.main()
