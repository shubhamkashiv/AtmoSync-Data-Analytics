"""PostgreSQL connection helpers for the AtmoSync operational services."""

import os

import psycopg
from psycopg.rows import dict_row


def connect_database():
    """Open a PostgreSQL connection using container or local environment values."""
    return psycopg.connect(
        host=os.environ.get("DATABASE_HOST", "127.0.0.1"),
        port=int(os.environ.get("DATABASE_PORT", "5432")),
        dbname=os.environ.get("POSTGRES_DB", "atmosync"),
        user=os.environ.get("POSTGRES_USER", "atmosync_app"),
        password=os.environ.get("POSTGRES_PASSWORD", ""),
        connect_timeout=5,
        row_factory=dict_row,
    )
