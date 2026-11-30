"""Security foundations: request ID validation and sensitive data redaction."""

from __future__ import annotations

import re
import uuid
from urllib.parse import urlsplit, urlunsplit

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

_SENSITIVE_QUERY_OR_KV_PATTERN = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|token|access[_-]?token|authorization)\s*([=:])\s*([^\s,;'\"]+)"
)
_BEARER_PATTERN = re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._~+/=-]+")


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


def redact_sensitive_text(text: str) -> str:
    """Redact common credential patterns from log messages."""
    sanitized = _BEARER_PATTERN.sub(r"\1 [REDACTED]", text)
    sanitized = _SENSITIVE_QUERY_OR_KV_PATTERN.sub(r"\1\2[REDACTED]", sanitized)
    return sanitized
