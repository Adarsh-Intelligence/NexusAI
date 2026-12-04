"""Centralized exception types and FastAPI exception handlers."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_request_id

logger = logging.getLogger(__name__)


class ErrorDetail(BaseModel):
    """Consistent error payload returned by all error responses."""

    code: str
    message: str
    request_id: str | None = None


class ErrorResponse(BaseModel):
    """Top-level error envelope."""

    error: ErrorDetail


class AppException(Exception):
    """Base application exception mapped to a safe HTTP error response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        code: str = "APPLICATION_ERROR",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class DatabaseUnavailableError(AppException):
    """Raised when the database cannot be reached or fails a health check."""

    def __init__(self, message: str = "Database service is unavailable.") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="DATABASE_UNAVAILABLE",
        )


class BadRequestError(AppException):
    """Raised when a client request violates business validation rules."""

    def __init__(self, message: str = "Invalid request.") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="BAD_REQUEST",
        )


class AuthenticationError(AppException):
    """Raised when authentication credentials or tokens are invalid."""

    def __init__(self, message: str = "Authentication failed.") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHORIZED",
        )


class AuthorizationError(AppException):
    """Raised when an authenticated user lacks permission for an action."""

    def __init__(self, message: str = "You do not have permission to perform this action.") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            code="FORBIDDEN",
        )


class NotFoundError(AppException):
    """Raised when a requested resource does not exist."""

    def __init__(self, message: str = "Resource not found.") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_404_NOT_FOUND,
            code="NOT_FOUND",
        )


class ConflictError(AppException):
    """Raised when a resource conflicts with an existing record."""

    def __init__(self, message: str = "Resource already exists.") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_409_CONFLICT,
            code="CONFLICT",
        )


class RateLimitExceededError(AppException):
    """Raised when a client exceeds the configured request rate limit."""

    def __init__(self, message: str = "Too many requests. Please try again later.") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="TOO_MANY_REQUESTS",
        )


class ProviderNotConfiguredError(AppException):
    """Raised when an AI provider is invoked without a configured API key."""

    def __init__(self, provider: str) -> None:
        super().__init__(
            message=f"AI provider '{provider}' is not configured. Please set its API key.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="PROVIDER_NOT_CONFIGURED",
        )


class ProviderExecutionError(AppException):
    """Raised when an AI provider call fails after configured retries."""

    def __init__(
        self,
        message: str = "AI provider request failed.",
        *,
        status_code: int = status.HTTP_502_BAD_GATEWAY,
        code: str = "PROVIDER_ERROR",
    ) -> None:
        super().__init__(message=message, status_code=status_code, code=code)


def _resolve_request_id(request: Request) -> str | None:
    """Read request_id from request state or logging context."""
    state_id = getattr(request.state, "request_id", None)
    if isinstance(state_id, str) and state_id:
        return state_id
    return get_request_id()


def _build_error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    request_id: str | None,
) -> JSONResponse:
    """Create a JSONResponse using the standardized ErrorResponse schema."""
    body = ErrorResponse(
        error=ErrorDetail(code=code, message=message, request_id=request_id)
    ).model_dump()
    return JSONResponse(status_code=status_code, content=body)


def _http_status_to_code(status_code: int) -> str:
    """Map an HTTP status code to a stable uppercase error code."""
    mapping = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        409: "CONFLICT",
        422: "VALIDATION_ERROR",
        429: "TOO_MANY_REQUESTS",
        503: "SERVICE_UNAVAILABLE",
    }
    return mapping.get(status_code, f"HTTP_{status_code}")


async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    """Handle custom AppException instances."""
    request_id = _resolve_request_id(request)
    logger.warning(
        "Application exception handled",
        extra={"error_code": exc.code, "status_code": exc.status_code, "request_id": request_id},
    )
    return _build_error_response(
        status_code=exc.status_code,
        code=exc.code,
        message=exc.message,
        request_id=request_id,
    )


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Handle FastAPI/Starlette HTTPException instances."""
    request_id = _resolve_request_id(request)
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return _build_error_response(
        status_code=exc.status_code,
        code=_http_status_to_code(exc.status_code),
        message=message,
        request_id=request_id,
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Handle request validation errors without exposing internal details."""
    request_id = _resolve_request_id(request)
    errors: list[dict[str, Any]] = [dict(err) for err in exc.errors()]
    summary = "; ".join(
        f"{'.'.join(str(loc) for loc in err.get('loc', ()))}: {err.get('msg', 'invalid')}"
        for err in errors
    )
    message = f"Validation error: {summary}" if summary else "Request validation failed."
    logger.info(
        "Request validation failed",
        extra={"request_id": request_id, "error_count": len(errors)},
    )
    return _build_error_response(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        code="VALIDATION_ERROR",
        message=message,
        request_id=request_id,
    )


async def sqlalchemy_exception_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    """Handle unexpected SQLAlchemy database errors safely."""
    request_id = _resolve_request_id(request)
    logger.exception("Database error encountered", extra={"request_id": request_id}, exc_info=exc)
    return _build_error_response(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="DATABASE_ERROR",
        message="A database error occurred.",
        request_id=request_id,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all handler for unexpected server errors."""
    request_id = _resolve_request_id(request)
    logger.exception("Unhandled server exception", extra={"request_id": request_id}, exc_info=exc)
    return _build_error_response(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        code="INTERNAL_SERVER_ERROR",
        message="An unexpected error occurred.",
        request_id=request_id,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register all centralized exception handlers on the FastAPI application."""
    app.add_exception_handler(AppException, app_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(
        StarletteHTTPException,
        http_exception_handler,  # type: ignore[arg-type]
    )
    app.add_exception_handler(
        RequestValidationError,
        validation_exception_handler,  # type: ignore[arg-type]
    )
    app.add_exception_handler(
        SQLAlchemyError,
        sqlalchemy_exception_handler,  # type: ignore[arg-type]
    )
    app.add_exception_handler(Exception, unhandled_exception_handler)
