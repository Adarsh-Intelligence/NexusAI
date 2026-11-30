"""Unit tests for security helper utilities."""

from __future__ import annotations

import uuid

from app.core.security import (
    redact_database_url,
    redact_sensitive_text,
    validate_or_generate_request_id,
)


def test_validate_or_generate_request_id_accepts_valid_value() -> None:
    """Valid caller-supplied request IDs are preserved."""
    assert validate_or_generate_request_id("req-123_abc.45") == "req-123_abc.45"


def test_validate_or_generate_request_id_replaces_invalid_or_missing() -> None:
    """Missing or unsafe request IDs fall back to a valid UUID4."""
    for bad_value in (None, "", "   ", "bad\nheader", "a" * 65, "req with spaces"):
        generated = validate_or_generate_request_id(bad_value)
        parsed = uuid.UUID(generated)
        assert parsed.version == 4


def test_redact_database_url_masks_credentials() -> None:
    """Database credentials are masked while host, port, and db name remain readable."""
    url = "postgresql+psycopg://nexus_user:super_secret_pw@db.internal:5432/nexusai"
    redacted = redact_database_url(url)
    assert "nexus_user" not in redacted
    assert "super_secret_pw" not in redacted
    assert "db.internal:5432/nexusai" in redacted


def test_redact_database_url_without_credentials() -> None:
    """URLs without userinfo are returned unchanged."""
    url = "sqlite+pysqlite:///:memory:"
    assert redact_database_url(url) == url


def test_redact_sensitive_text_masks_secrets() -> None:
    """Common credential patterns are redacted from log text."""
    raw = "Auth failed for Bearer abc.def.ghi with password=mysecret and api_key:key123"
    redacted = redact_sensitive_text(raw)
    assert "abc.def.ghi" not in redacted
    assert "mysecret" not in redacted
    assert "key123" not in redacted
    assert "[REDACTED]" in redacted
