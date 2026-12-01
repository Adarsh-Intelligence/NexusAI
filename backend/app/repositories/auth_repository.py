"""Data access repository for sessions, refresh tokens, and password reset tokens."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.auth import PasswordResetToken, RefreshToken, UserSession
from app.models.user import utc_now


class AuthRepository:
    """Repository encapsulating database operations for authentication artifacts."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def create_session(
        self,
        *,
        user_id: uuid.UUID,
        expires_at: datetime,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> UserSession:
        """Create and flush a new user session."""
        session = UserSession(
            user_id=user_id,
            expires_at=expires_at,
            ip_address=ip_address,
            user_agent=user_agent[:512] if user_agent else None,
        )
        self._db.add(session)
        self._db.flush()
        return session

    def get_session(self, session_id: uuid.UUID) -> UserSession | None:
        """Fetch a session by its ID."""
        stmt = select(UserSession).where(UserSession.id == session_id)
        return self._db.scalar(stmt)

    def list_user_sessions(self, user_id: uuid.UUID) -> list[UserSession]:
        """List all sessions belonging to a user ordered by newest first."""
        stmt = (
            select(UserSession)
            .where(UserSession.user_id == user_id)
            .order_by(UserSession.created_at.desc())
        )
        return list(self._db.scalars(stmt).all())

    def revoke_session(self, session_id: uuid.UUID) -> None:
        """Revoke a session and all refresh tokens bound to it."""
        now = utc_now()
        self._db.execute(
            update(UserSession)
            .where(UserSession.id == session_id, UserSession.is_revoked.is_(False))
            .values(is_revoked=True, revoked_at=now)
        )
        self._db.execute(
            update(RefreshToken)
            .where(RefreshToken.session_id == session_id, RefreshToken.is_revoked.is_(False))
            .values(is_revoked=True, revoked_at=now)
        )
        self._db.flush()

    def revoke_all_user_sessions(self, user_id: uuid.UUID) -> None:
        """Revoke every active session and refresh token for a user."""
        now = utc_now()
        self._db.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.is_revoked.is_(False))
            .values(is_revoked=True, revoked_at=now)
        )
        self._db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.is_revoked.is_(False))
            .values(is_revoked=True, revoked_at=now)
        )
        self._db.flush()

    def create_refresh_token(
        self,
        *,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
        token_hash: str,
        jti: str,
        expires_at: datetime,
    ) -> RefreshToken:
        """Persist a hashed refresh token."""
        record = RefreshToken(
            user_id=user_id,
            session_id=session_id,
            token_hash=token_hash,
            jti=jti,
            expires_at=expires_at,
        )
        self._db.add(record)
        self._db.flush()
        return record

    def get_refresh_token_by_hash(self, token_hash: str) -> RefreshToken | None:
        """Fetch a refresh token record by its SHA-256 hash."""
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        return self._db.scalar(stmt)

    def mark_refresh_token_rotated(
        self,
        old_token: RefreshToken,
        *,
        replaced_by_token_id: uuid.UUID,
    ) -> None:
        """Mark an existing refresh token as revoked and link its replacement."""
        old_token.is_revoked = True
        old_token.revoked_at = utc_now()
        old_token.replaced_by_token_id = replaced_by_token_id
        self._db.flush()

    def create_password_reset_token(
        self,
        *,
        user_id: uuid.UUID,
        token_hash: str,
        expires_at: datetime,
    ) -> PasswordResetToken:
        """Invalidate prior unused reset tokens and create a new single-use reset token."""
        now = utc_now()
        self._db.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user_id,
                PasswordResetToken.is_used.is_(False),
            )
            .values(is_used=True, used_at=now)
        )
        record = PasswordResetToken(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        self._db.add(record)
        self._db.flush()
        return record

    def get_password_reset_token_by_hash(self, token_hash: str) -> PasswordResetToken | None:
        """Fetch a password reset token by its SHA-256 hash."""
        stmt = select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
        return self._db.scalar(stmt)

    def mark_password_reset_token_used(self, record: PasswordResetToken) -> None:
        """Mark a password reset token as consumed."""
        record.is_used = True
        record.used_at = utc_now()
        self._db.flush()
