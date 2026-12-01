"""Integration tests for FastAPI endpoints, middleware, and error responses."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.config import Settings
from app.main import create_app


def test_health_endpoint(client: TestClient) -> None:
    """GET /api/v1/health returns healthy status and app name."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "app": "NexusAI"}
    assert "X-Request-ID" in response.headers


def test_readiness_endpoint_connected(client: TestClient) -> None:
    """GET /api/v1/ready returns ready when database is reachable."""
    response = client.get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "connected"}


def test_readiness_endpoint_unavailable(app: FastAPI) -> None:
    """GET /api/v1/ready returns 503 and safe JSON when database is unreachable."""
    with TestClient(app, raise_server_exceptions=False) as test_client:
        broken_engine = create_engine(
            "postgresql+psycopg://bad:secret@127.0.0.1:1/nonexistent?connect_timeout=1"
        )
        app.state.engine = broken_engine
        try:
            response = test_client.get("/api/v1/ready")
        finally:
            broken_engine.dispose()

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "unavailable"}
    assert "secret" not in response.text


def test_request_id_propagation_and_sanitization(client: TestClient) -> None:
    """Valid X-Request-ID is echoed; invalid X-Request-ID is replaced."""
    valid_response = client.get("/api/v1/health", headers={"X-Request-ID": "trace-abc-123"})
    assert valid_response.headers["X-Request-ID"] == "trace-abc-123"

    invalid_response = client.get("/api/v1/health", headers={"X-Request-ID": "bad header value!"})
    returned_id = invalid_response.headers["X-Request-ID"]
    assert returned_id != "bad header value!"
    assert len(returned_id) == 36


def test_not_found_returns_consistent_error_format(client: TestClient) -> None:
    """Unknown routes return the standardized ErrorResponse envelope."""
    response = client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "req-404"})
    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "NOT_FOUND",
            "message": "Not Found",
            "request_id": "req-404",
        }
    }


def test_unhandled_exception_returns_safe_500(app: FastAPI) -> None:
    """Unhandled exceptions in routes return 500 without stack trace."""

    @app.get("/api/v1/boom")
    def boom() -> None:
        raise RuntimeError("sensitive internal trace")

    with TestClient(app, raise_server_exceptions=False) as test_client:
        response = test_client.get("/api/v1/boom", headers={"X-Request-ID": "req-500"})

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected error occurred.",
            "request_id": "req-500",
        }
    }


def test_cors_headers_for_allowed_origin(client: TestClient) -> None:
    """Configured CORS origins receive Access-Control-Allow-Origin header."""
    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_docs_disabled_in_production() -> None:
    """OpenAPI docs endpoints are disabled by default in production."""
    prod_settings = Settings(
        _env_file=None,
        APP_ENV="production",
        DEBUG=False,
        DATABASE_URL="sqlite+pysqlite:///:memory:",
        CORS_ORIGINS=["https://nexusai.example"],
        JWT_SECRET_KEY="prod-test-only-secret-key-with-32-plus-bytes",
    )
    prod_app = create_app(prod_settings)
    with TestClient(prod_app) as prod_client:
        assert prod_client.get("/docs").status_code == 404
        assert prod_client.get("/redoc").status_code == 404


@pytest.mark.asyncio
async def test_async_client_health_and_ready(async_client: httpx.AsyncClient) -> None:
    """Async HTTPX client can call versioned health and readiness endpoints."""
    health_resp = await async_client.get("/api/v1/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["status"] == "healthy"

    ready_resp = await async_client.get("/api/v1/ready")
    assert ready_resp.status_code == 200
    assert ready_resp.json()["database"] == "connected"
