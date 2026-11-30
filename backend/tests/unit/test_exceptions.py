"""Unit tests for centralized exception handling."""

from __future__ import annotations

import json

import pytest
from fastapi import Request
from sqlalchemy.exc import OperationalError

from app.core.exceptions import (
    AppException,
    DatabaseUnavailableError,
    app_exception_handler,
    sqlalchemy_exception_handler,
    unhandled_exception_handler,
)


def _make_dummy_request(request_id: str = "req-exc-1") -> Request:
    scope = {"type": "http", "method": "GET", "path": "/test", "headers": []}
    request = Request(scope)
    request.state.request_id = request_id
    return request


@pytest.mark.asyncio
async def test_app_exception_handler_formats_error_envelope() -> None:
    """AppException renders standardized JSON error payload."""
    request = _make_dummy_request("req-app-1")
    exc = DatabaseUnavailableError()
    response = await app_exception_handler(request, exc)

    assert response.status_code == 503
    payload = json.loads(bytes(response.body))
    assert payload == {
        "error": {
            "code": "DATABASE_UNAVAILABLE",
            "message": "Database service is unavailable.",
            "request_id": "req-app-1",
        }
    }


@pytest.mark.asyncio
async def test_sqlalchemy_exception_handler_hides_internal_details() -> None:
    """SQLAlchemyError responses never leak SQL or connection details."""
    request = _make_dummy_request("req-db-1")
    exc = OperationalError("SELECT 1", {}, Exception("secret host 10.0.0.5 failed"))
    response = await sqlalchemy_exception_handler(request, exc)

    assert response.status_code == 503
    body_text = bytes(response.body).decode("utf-8")
    assert "10.0.0.5" not in body_text
    assert "SELECT 1" not in body_text
    payload = json.loads(body_text)
    assert payload["error"]["code"] == "DATABASE_ERROR"
    assert payload["error"]["request_id"] == "req-db-1"


@pytest.mark.asyncio
async def test_unhandled_exception_handler_hides_stack_trace() -> None:
    """Unhandled exceptions return a safe 500 response without stack traces."""
    request = _make_dummy_request("req-500-1")
    exc = RuntimeError("internal sensitive failure")
    response = await unhandled_exception_handler(request, exc)

    assert response.status_code == 500
    body_text = bytes(response.body).decode("utf-8")
    assert "internal sensitive failure" not in body_text
    payload = json.loads(body_text)
    assert payload == {
        "error": {
            "code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected error occurred.",
            "request_id": "req-500-1",
        }
    }


def test_custom_app_exception_attributes() -> None:
    """AppException stores status_code, code, and message."""
    exc = AppException("Bad input", status_code=400, code="BAD_INPUT")
    assert exc.status_code == 400
    assert exc.code == "BAD_INPUT"
    assert exc.message == "Bad input"
