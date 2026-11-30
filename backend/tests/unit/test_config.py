"""Unit tests for centralized configuration management."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_loads_valid_values() -> None:
    """Valid settings initialize with expected defaults and normalized values."""
    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/nexusai",
        LOG_LEVEL="debug",
        API_V1_PREFIX="/api/v1/",
        CORS_ORIGINS="http://localhost:3000, http://localhost:5173",
    )

    assert settings.APP_NAME == "NexusAI"
    assert settings.LOG_LEVEL == "DEBUG"
    assert settings.API_V1_PREFIX == "/api/v1"
    assert settings.CORS_ORIGINS == ["http://localhost:3000", "http://localhost:5173"]
    assert settings.docs_enabled is True


def test_settings_requires_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing DATABASE_URL fails clearly with ValidationError."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_rejects_invalid_database_url() -> None:
    """Invalid DATABASE_URL without scheme fails validation."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, DATABASE_URL="not-a-valid-url")


def test_settings_rejects_invalid_api_prefix() -> None:
    """API_V1_PREFIX must begin with a forward slash."""
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DATABASE_URL="sqlite+pysqlite:///:memory:",
            API_V1_PREFIX="api/v1",
        )


def test_production_disallows_debug_mode() -> None:
    """Production environment must not allow DEBUG=True."""
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=True,
            DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/nexusai",
            CORS_ORIGINS=["https://app.nexusai.example"],
        )


def test_production_disallows_wildcard_cors_with_credentials() -> None:
    """Production environment must reject '*' CORS origin when credentials are enabled."""
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=False,
            DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/nexusai",
            CORS_ORIGINS=["*"],
            CORS_ALLOW_CREDENTIALS=True,
        )


def test_production_disables_docs_by_default() -> None:
    """OpenAPI docs are disabled by default in production."""
    settings = Settings(
        _env_file=None,
        APP_ENV="production",
        DEBUG=False,
        DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/nexusai",
        CORS_ORIGINS=["https://app.nexusai.example"],
    )
    assert settings.docs_enabled is False
