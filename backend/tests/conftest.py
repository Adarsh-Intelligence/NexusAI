"""Pytest fixtures using isolated test configuration."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.rate_limit import auth_rate_limiter, chat_rate_limiter
from app.db.base import Base
from app.main import create_app


@pytest.fixture(autouse=True)
def reset_rate_limiter() -> Iterator[None]:
    """Reset in-memory rate limiter state before and after every test."""
    auth_rate_limiter.reset()
    chat_rate_limiter.reset()
    yield
    auth_rate_limiter.reset()
    chat_rate_limiter.reset()


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    """Provide isolated test settings without touching the development database."""
    default_sqlite = f"sqlite+pysqlite:///{(tmp_path / 'test.db').as_posix()}"
    test_db_url = os.environ.get("TEST_DATABASE_URL", default_sqlite)
    return Settings(
        _env_file=None,
        APP_NAME="NexusAI",
        APP_ENV="test",
        APP_VERSION="0.1.0",
        DEBUG=False,
        API_V1_PREFIX="/api/v1",
        DATABASE_URL=test_db_url,
        LOG_LEVEL="DEBUG",
        CORS_ORIGINS=["http://localhost:3000"],
        CORS_ALLOW_CREDENTIALS=True,
        JWT_SECRET_KEY="test-only-jwt-secret-key-with-32-plus-bytes",
        AUTH_RATE_LIMIT_MAX_ATTEMPTS=100,
    )


@pytest.fixture
def app(test_settings: Settings) -> FastAPI:
    """Create a FastAPI application configured for testing."""
    return create_app(test_settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """Provide a synchronous TestClient with schema initialized on the test DB."""
    with TestClient(app, raise_server_exceptions=False) as test_client:
        Base.metadata.create_all(bind=app.state.engine)
        try:
            yield test_client
        finally:
            Base.metadata.drop_all(bind=app.state.engine)


@pytest.fixture
async def async_client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Provide an asynchronous HTTPX client for async integration tests."""
    async with app.router.lifespan_context(app):
        Base.metadata.create_all(bind=app.state.engine)
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        try:
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                yield client
        finally:
            Base.metadata.drop_all(bind=app.state.engine)
