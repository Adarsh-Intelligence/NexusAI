"""Pytest fixtures using isolated test configuration."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Provide isolated test settings without touching the development database."""
    test_db_url = os.environ.get("TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
    return Settings(
        APP_NAME="NexusAI",
        APP_ENV="test",
        APP_VERSION="0.1.0",
        DEBUG=False,
        API_V1_PREFIX="/api/v1",
        DATABASE_URL=test_db_url,
        LOG_LEVEL="DEBUG",
        CORS_ORIGINS=["http://localhost:3000"],
        CORS_ALLOW_CREDENTIALS=True,
    )


@pytest.fixture
def app(test_settings: Settings) -> FastAPI:
    """Create a FastAPI application configured for testing."""
    return create_app(test_settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """Provide a synchronous TestClient with lifespan events executed."""
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
async def async_client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Provide an asynchronous HTTPX client for async integration tests."""
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
