"""Tests for Superset configuration driven by local project environment."""

import importlib.util
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest


CONFIG_PATH = (
    Path(__file__).resolve().parents[1]
    / "superset"
    / "superset_config.py"
)


def load_config():
    spec = importlib.util.spec_from_file_location(
        "atmosync_superset_config",
        CONFIG_PATH,
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_superset_metadata_connection_uses_project_environment(monkeypatch):
    monkeypatch.setenv("SUPERSET_SECRET_KEY", "s" * 40)
    monkeypatch.setenv("POSTGRES_USER", "configured-user")
    monkeypatch.setenv("POSTGRES_PASSWORD", "configured-password")
    monkeypatch.setenv("DATABASE_HOST", "configured-host")
    monkeypatch.setenv("DATABASE_PORT", "5433")

    config = load_config()
    uri = urlsplit(config.SQLALCHEMY_DATABASE_URI)

    assert config.SECRET_KEY == "s" * 40
    assert unquote(uri.username) == "configured-user"
    assert unquote(uri.password) == "configured-password"
    assert uri.hostname == "configured-host"
    assert uri.port == 5433
    assert uri.path == "/superset_metadata"
    assert config.WTF_CSRF_ENABLED is True


def test_superset_requires_a_nontrivial_secret_key(monkeypatch):
    monkeypatch.setenv("SUPERSET_SECRET_KEY", "short")

    with pytest.raises(RuntimeError, match="at least 32 characters"):
        load_config()
