"""Local Superset configuration backed by the project's PostgreSQL service."""

import os
from urllib.parse import quote


SECRET_KEY = os.environ.get("SUPERSET_SECRET_KEY", "")
if len(SECRET_KEY) < 32:
    raise RuntimeError(
        "SUPERSET_SECRET_KEY must be configured with at least 32 characters."
    )

database_user = quote(os.environ.get("POSTGRES_USER", "atmosync_app"), safe="")
database_password = quote(os.environ.get("POSTGRES_PASSWORD", ""), safe="")
database_host = os.environ.get("DATABASE_HOST", "postgres")
database_port = int(os.environ.get("DATABASE_PORT", "5432"))
SQLALCHEMY_DATABASE_URI = (
    "postgresql+psycopg2://{}:{}@{}:{}/superset_metadata".format(
        database_user,
        database_password,
        database_host,
        database_port,
    )
)

WTF_CSRF_ENABLED = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
ROW_LIMIT = 1000
SQL_MAX_ROW = 1000
