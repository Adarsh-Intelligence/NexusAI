"""Shared API v1 dependencies for settings, database, authentication, and RBAC."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.rate_limit import auth_rate_limiter, chat_rate_limiter
from app.core.security import decode_jwt_token, ensure_utc
from app.db.session import get_db
from app.models.user import User, UserRole, utc_now
from app.repositories.auth_repository import AuthRepository
from app.repositories.user_repository import UserRepository

__all__ = [
    "get_app_settings",
    "get_current_session_id",
    "get_current_user",
    "get_db",
    "get_db_engine",
    "rate_limit_auth",
    "rate_limit_chat",
    "require_admin",
    "require_roles",
]

_bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    """Return the active application Settings instance."""
    settings: Settings = request.app.state.settings
    return settings


def get_db_engine(request: Request) -> Engine:
    """Return the active SQLAlchemy Engine instance."""
    engine: Engine = request.app.state.engine
    return engine


def rate_limit_auth(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> None:
    """Enforce sliding-window rate limiting on authentication endpoints."""
    client_host = request.client.host if request.client else "unknown"
    key = f"{request.url.path}:{client_host}"
    auth_rate_limiter.check(
        key,
        max_attempts=settings.AUTH_RATE_LIMIT_MAX_ATTEMPTS,
        window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
    )


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> User:
    """Validate Bearer JWT access token, active session, and active user account."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Authentication credentials were not provided.")

    payload = decode_jwt_token(
        credentials.credentials,
        expected_type="access",
        settings=settings,
    )

    try:
        user_id = uuid.UUID(str(payload["sub"]))
        session_id = uuid.UUID(str(payload["sid"]))
    except ValueError as exc:
        raise AuthenticationError("Malformed token identifiers.") from exc

    auth_repo = AuthRepository(db)
    session = auth_repo.get_session(session_id)
    if (
        session is None
        or session.user_id != user_id
        or session.is_revoked
        or ensure_utc(session.expires_at) <= utc_now()
    ):
        raise AuthenticationError("Session has been revoked or expired.")

    user_repo = UserRepository(db)
    user = user_repo.get_by_id(user_id)
    if user is None or not user.is_active or user.is_deleted:
        raise AuthenticationError("User account is inactive.")

    request.state.session_id = session_id
    return user


def get_current_session_id(
    request: Request,
    _user: Annotated[User, Depends(get_current_user)],
) -> uuid.UUID:
    """Return the validated session UUID for the current authenticated request."""
    session_id: uuid.UUID = request.state.session_id
    return session_id


def require_roles(*allowed_roles: UserRole) -> Callable[[User], User]:
    """Build a FastAPI dependency enforcing that the caller holds an allowed role."""
    allowed = {role.value for role in allowed_roles}

    def _role_checker(current_user: Annotated[User, Depends(get_current_user)]) -> User:
        if current_user.role not in allowed:
            raise AuthorizationError("Insufficient permissions for this operation.")
        return current_user

    return _role_checker


require_admin = require_roles(UserRole.ADMIN)


def rate_limit_chat(
    current_user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> None:
    """Enforce per-user sliding-window rate limiting on chat message endpoints."""
    chat_rate_limiter.check(
        f"chat:{current_user.id}",
        max_attempts=settings.CHAT_RATE_LIMIT_MAX_MESSAGES,
        window_seconds=settings.CHAT_RATE_LIMIT_WINDOW_SECONDS,
    )
