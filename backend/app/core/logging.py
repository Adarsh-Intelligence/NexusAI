"""Structured JSON logging configuration and request context propagation."""

from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

_request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)

_SENSITIVE_QUERY_OR_KV_PATTERN = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|token|access[_-]?token|authorization)\s*([=:])\s*([^\s,;'\"]+)"
)
_BEARER_PATTERN = re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._~+/=-]+")


def redact_sensitive_text(text: str) -> str:
    """Redact common credential patterns from log messages."""
    sanitized = _BEARER_PATTERN.sub(r"\1 [REDACTED]", text)
    sanitized = _SENSITIVE_QUERY_OR_KV_PATTERN.sub(r"\1\2[REDACTED]", sanitized)
    return sanitized


_STANDARD_RECORD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)

_SENSITIVE_EXTRA_KEYS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "secret_key",
        "access_key",
        "api_key",
        "apikey",
        "token",
        "hf_token",
        "gemini_api_key",
        "openai_api_key",
        "groq_api_key",
        "qdrant_api_key",
        "neo4j_password",
        "s3_access_key",
        "s3_secret_key",
        "access_token",
        "refresh_token",
        "authorization",
        "database_url",
        "credentials",
    }
)


def set_request_id(request_id: str | None) -> None:
    """Bind the current request ID to the logging context."""
    _request_id_ctx.set(request_id)


def get_request_id() -> str | None:
    """Retrieve the current request ID from the logging context."""
    return _request_id_ctx.get()


class JsonLogFormatter(logging.Formatter):
    """Format log records as single-line structured JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize a LogRecord to JSON with timestamp, severity, logger, and context."""
        message = redact_sensitive_text(record.getMessage())
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": message,
        }

        request_id = getattr(record, "request_id", None) or get_request_id()
        if request_id:
            payload["request_id"] = request_id

        for key, value in record.__dict__.items():
            if key in _STANDARD_RECORD_ATTRS or key == "request_id" or key.startswith("_"):
                continue
            if key.lower() in _SENSITIVE_EXTRA_KEYS:
                payload[key] = "[REDACTED]"
            elif isinstance(value, str):
                payload[key] = redact_sensitive_text(value)
            else:
                payload[key] = value

        if record.exc_info:
            payload["traceback"] = redact_sensitive_text(self.formatException(record.exc_info))

        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(log_level: str = "INFO") -> None:
    """Configure root logging with structured JSON output to stdout."""
    level = getattr(logging, log_level.upper(), logging.INFO)

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.setFormatter(JsonLogFormatter())

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(level)
    root_logger.addHandler(handler)

    for logger_name in ("uvicorn", "uvicorn.error"):
        lib_logger = logging.getLogger(logger_name)
        lib_logger.handlers.clear()
        lib_logger.propagate = True
        lib_logger.setLevel(level)

    # Silence default uvicorn.access because RequestLoggingMiddleware emits structured access logs.
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.handlers.clear()
    access_logger.propagate = False
