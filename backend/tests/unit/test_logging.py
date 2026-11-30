"""Unit tests for structured JSON logging."""

from __future__ import annotations

import json
import logging

from app.core.logging import JsonLogFormatter, configure_logging, set_request_id


def test_json_log_formatter_includes_required_fields() -> None:
    """Formatted log output includes timestamp, severity, logger, message, and request_id."""
    formatter = JsonLogFormatter()
    set_request_id("req-test-001")
    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=10,
            msg="Test message %s",
            args=("ok",),
            exc_info=None,
        )
        parsed = json.loads(formatter.format(record))
    finally:
        set_request_id(None)

    assert parsed["severity"] == "INFO"
    assert parsed["logger"] == "app.test"
    assert parsed["message"] == "Test message ok"
    assert parsed["request_id"] == "req-test-001"
    assert "timestamp" in parsed


def test_json_log_formatter_redacts_sensitive_extras_and_text() -> None:
    """Sensitive extra fields and inline secrets are redacted."""
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="app.test",
        level=logging.WARNING,
        pathname=__file__,
        lineno=20,
        msg="Attempted login with password=secret123",
        args=(),
        exc_info=None,
    )
    record.api_key = "sk-live-12345"
    parsed = json.loads(formatter.format(record))

    assert "secret123" not in parsed["message"]
    assert parsed["api_key"] == "[REDACTED]"


def test_json_log_formatter_includes_traceback_on_exception() -> None:
    """Exception info is serialized into the traceback field."""
    formatter = JsonLogFormatter()
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        import sys

        record = logging.LogRecord(
            name="app.test",
            level=logging.ERROR,
            pathname=__file__,
            lineno=30,
            msg="Failure occurred",
            args=(),
            exc_info=sys.exc_info(),
        )
    parsed = json.loads(formatter.format(record))
    assert "traceback" in parsed
    assert "RuntimeError: boom" in parsed["traceback"]


def test_configure_logging_sets_root_level() -> None:
    """configure_logging applies the requested log level and JSON formatter."""
    configure_logging("WARNING")
    root = logging.getLogger()
    assert root.level == logging.WARNING
    assert len(root.handlers) == 1
    assert isinstance(root.handlers[0].formatter, JsonLogFormatter)
