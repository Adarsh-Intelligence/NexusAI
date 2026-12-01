"""Security foundations: request IDs, redaction, Argon2 hashing, and JWT utilities."""

from __future__ import annotations

import hashlib
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlsplit, urlunsplit

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from jwt.exceptions import InvalidTokenError

from app.core.config import Settings
from app.core.exceptions import AuthenticationError, BadRequestError
from app.core.logging import redact_sensitive_text

__all__ = [
    "REQUEST_ID_HEADER",
    "create_access_token",
    "create_refresh_token",
    "decode_jwt_token",
    "ensure_utc",
    "generate_secure_token",
    "hash_password",
    "hash_token",
    "redact_database_url",
    "redact_sensitive_text",
    "validate_or_generate_request_id",
    "validate_password_strength",
    "verify_password",
]

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

_password_hasher = PasswordHasher()

TokenType = Literal["access", "refresh"]


def validate_or_generate_request_id(raw_request_id: str | None) -> str:
    """Return a validated incoming request ID or generate a new UUID4 string."""
    if raw_request_id is not None:
        candidate = raw_request_id.strip()
        if _REQUEST_ID_PATTERN.match(candidate):
            return candidate
    return str(uuid.uuid4())


def redact_database_url(url: str) -> str:
    """Mask userinfo credentials in a database connection URL."""
    try:
        parts = urlsplit(url)
        if parts.username is None and parts.password is None:
            return url
        host_port = parts.hostname or ""
        if parts.port is not None:
            host_port = f"{host_port}:{parts.port}"
        netloc = f"***:***@{host_port}" if host_port else "***:***"
        return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    except ValueError:
        return "<redacted-url>"


def ensure_utc(dt: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def validate_password_strength(password: str) -> None:
    """Enforce baseline password complexity requirements."""
    if len(password) < 8:
        raise BadRequestError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise BadRequestError("Password must not exceed 128 characters.")
    if not re.search(r"[A-Z]", password):
        raise BadRequestError("Password must contain at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        raise BadRequestError("Password must contain at least one lowercase letter.")
    if not re.search(r"\d", password):
        raise BadRequestError("Password must contain at least one digit.")


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _password_hasher.verify(hashed_password, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def generate_secure_token(num_bytes: int = 32) -> str:
    """Generate a cryptographically secure URL-safe random token."""
    return secrets.token_urlsafe(num_bytes)


def hash_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of a raw token for safe database storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(
    *,
    user_id: uuid.UUID,
    role: str,
    session_id: uuid.UUID,
    settings: Settings,
) -> str:
    """Create a signed JWT access token."""
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "sid": str(session_id),
        "jti": str(uuid.uuid4()),
        "type": "access",
        "iat": now,
        "exp": expires_at,
    }
    return jwt.encode(
        payload,
        settings.JWT_SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )


def create_refresh_token(
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    settings: Settings,
) -> tuple[str, str, datetime]:
    """Create a signed JWT refresh token and return `(token, jti, expires_at)`."""
    now = datetime.now(UTC)
    expires_at = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    jti = str(uuid.uuid4())
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "sid": str(session_id),
        "jti": jti,
        "type": "refresh",
        "iat": now,
        "exp": expires_at,
    }
    token = jwt.encode(
        payload,
        settings.JWT_SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )
    return token, jti, expires_at


def decode_jwt_token(
    token: str,
    *,
    expected_type: TokenType,
    settings: Settings,
) -> dict[str, Any]:
    """Decode and validate a JWT token's signature, expiration, and token type."""
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            settings.JWT_SECRET_KEY.get_secret_value(),
            algorithms=[settings.JWT_ALGORITHM],
        )
    except InvalidTokenError as exc:
        raise AuthenticationError("Invalid or expired token.") from exc

    if payload.get("type") != expected_type:
        raise AuthenticationError("Invalid token type.")
    if not payload.get("sub") or not payload.get("sid"):
        raise AuthenticationError("Malformed token payload.")
    return payload
