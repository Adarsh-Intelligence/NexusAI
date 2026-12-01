"""Unit tests for security helper utilities."""

from __future__ import annotations

import uuid

import pytest

from app.core.config import Settings
from app.core.exceptions import AuthenticationError, BadRequestError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_jwt_token,
    generate_secure_token,
    hash_password,
    hash_token,
    redact_database_url,
    redact_sensitive_text,
    validate_or_generate_request_id,
    validate_password_strength,
    verify_password,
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


def test_argon2_password_hashing_and_verification() -> None:
    """Argon2id hashes passwords and verifies matches/mismatches safely."""
    hashed = hash_password("StrongPass123")
    assert hashed.startswith("$argon2")
    assert verify_password("StrongPass123", hashed) is True
    assert verify_password("WrongPass123", hashed) is False
    assert verify_password("StrongPass123", "not-a-valid-hash") is False


def test_validate_password_strength() -> None:
    """Weak passwords raise BadRequestError with clear messages."""
    validate_password_strength("ValidPass1")
    for weak in ("short1A", "alllowercase1", "ALLUPPERCASE1", "NoDigitsHere"):
        with pytest.raises(BadRequestError):
            validate_password_strength(weak)


def test_jwt_create_and_decode_enforces_token_type(test_settings: Settings) -> None:
    """Access and refresh JWTs decode cleanly and reject mismatched token types."""
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()

    access_token = create_access_token(
        user_id=user_id,
        role="user",
        session_id=session_id,
        settings=test_settings,
    )
    decoded = decode_jwt_token(access_token, expected_type="access", settings=test_settings)
    assert decoded["sub"] == str(user_id)
    assert decoded["sid"] == str(session_id)
    assert decoded["role"] == "user"

    with pytest.raises(AuthenticationError):
        decode_jwt_token(access_token, expected_type="refresh", settings=test_settings)

    refresh_token, jti, _expires = create_refresh_token(
        user_id=user_id,
        session_id=session_id,
        settings=test_settings,
    )
    decoded_refresh = decode_jwt_token(
        refresh_token, expected_type="refresh", settings=test_settings
    )
    assert decoded_refresh["jti"] == jti


def test_secure_token_and_sha256_hash() -> None:
    """Generated tokens are unique and hash deterministically."""
    t1 = generate_secure_token()
    t2 = generate_secure_token()
    assert t1 != t2
    assert len(hash_token(t1)) == 64
    assert hash_token(t1) == hash_token(t1)
