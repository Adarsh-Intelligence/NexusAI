"""Business logic for authentication, token rotation, sessions, and password recovery."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    AuthenticationError,
    BadRequestError,
    ConflictError,
    NotFoundError,
)
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_jwt_token,
    ensure_utc,
    generate_secure_token,
    hash_password,
    hash_token,
    validate_password_strength,
    verify_password,
)
from app.models.auth import UserSession
from app.models.user import User, utc_now
from app.repositories.auth_repository import AuthRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    RegisterRequest,
    TokenPairResponse,
)
from app.schemas.user import UserResponse

logger = logging.getLogger(__name__)


class AuthService:
    """Service coordinating registration, login, JWT rotation, and password resets."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self._db = db
        self._settings = settings
        self._users = UserRepository(db)
        self._auth = AuthRepository(db)

    def register(self, payload: RegisterRequest) -> User:
        """Register a new user account with Argon2 password hashing."""
        validate_password_strength(payload.password)

        if self._users.get_by_email(payload.email) is not None:
            raise ConflictError("An account with this email already exists.")
        if self._users.get_by_username(payload.username) is not None:
            raise ConflictError("This username is already taken.")

        user = self._users.create(
            email=payload.email,
            username=payload.username,
            hashed_password=hash_password(payload.password),
            full_name=payload.full_name,
        )
        self._db.commit()
        self._db.refresh(user)
        logger.info("User registered", extra={"user_id": str(user.id)})
        return user

    def login(
        self,
        payload: LoginRequest,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> AuthResponse:
        """Authenticate a user and issue an access/refresh token pair."""
        user = self._users.get_by_identifier(payload.identifier)
        if user is None or not user.is_active or user.is_deleted:
            raise AuthenticationError("Invalid credentials.")

        now = utc_now()
        if user.locked_until is not None and ensure_utc(user.locked_until) > now:
            raise AuthenticationError("Account is temporarily locked due to failed login attempts.")

        if not verify_password(payload.password, user.hashed_password):
            lockout_until = now + timedelta(minutes=self._settings.AUTH_LOCKOUT_MINUTES)
            self._users.record_failed_login(
                user,
                max_attempts=self._settings.AUTH_MAX_FAILED_LOGINS,
                lockout_until=lockout_until,
            )
            self._db.commit()
            logger.warning("Failed login attempt", extra={"user_id": str(user.id)})
            raise AuthenticationError("Invalid credentials.")

        self._users.reset_failed_logins(user)

        session_expires_at = now + timedelta(days=self._settings.REFRESH_TOKEN_EXPIRE_DAYS)
        session = self._auth.create_session(
            user_id=user.id,
            expires_at=session_expires_at,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        tokens = self._issue_token_pair(user=user, session_id=session.id)
        self._db.commit()
        logger.info(
            "User logged in",
            extra={"user_id": str(user.id), "session_id": str(session.id)},
        )
        return AuthResponse(user=UserResponse.model_validate(user), tokens=tokens)

    def refresh_tokens(self, raw_refresh_token: str) -> TokenPairResponse:
        """Rotate a valid refresh token and detect token reuse."""
        decoded = decode_jwt_token(
            raw_refresh_token,
            expected_type="refresh",
            settings=self._settings,
        )
        token_hash = hash_token(raw_refresh_token)
        stored = self._auth.get_refresh_token_by_hash(token_hash)
        if stored is None:
            raise AuthenticationError("Invalid refresh token.")

        now = utc_now()
        if stored.is_revoked:
            # Refresh token reuse detected: revoke the entire session immediately.
            self._auth.revoke_session(stored.session_id)
            self._db.commit()
            logger.warning(
                "Refresh token reuse detected; session revoked",
                extra={"user_id": str(stored.user_id), "session_id": str(stored.session_id)},
            )
            raise AuthenticationError("Refresh token has already been used or revoked.")

        if ensure_utc(stored.expires_at) <= now:
            raise AuthenticationError("Refresh token has expired.")

        session = self._auth.get_session(stored.session_id)
        if session is None or session.is_revoked or ensure_utc(session.expires_at) <= now:
            raise AuthenticationError("Session is no longer active.")

        user = self._users.get_by_id(uuid.UUID(str(decoded["sub"])))
        if user is None or not user.is_active or user.is_deleted:
            raise AuthenticationError("User account is inactive.")

        new_raw_refresh, new_jti, new_expires = create_refresh_token(
            user_id=user.id,
            session_id=session.id,
            settings=self._settings,
        )
        new_stored = self._auth.create_refresh_token(
            user_id=user.id,
            session_id=session.id,
            token_hash=hash_token(new_raw_refresh),
            jti=new_jti,
            expires_at=new_expires,
        )
        self._auth.mark_refresh_token_rotated(stored, replaced_by_token_id=new_stored.id)

        access_token = create_access_token(
            user_id=user.id,
            role=user.role,
            session_id=session.id,
            settings=self._settings,
        )
        self._db.commit()
        return TokenPairResponse(
            access_token=access_token,
            refresh_token=new_raw_refresh,
            expires_in=self._settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )

    def logout(self, *, session_id: uuid.UUID, user_id: uuid.UUID) -> None:
        """Revoke the caller's current session."""
        session = self._auth.get_session(session_id)
        if session is not None and session.user_id == user_id:
            self._auth.revoke_session(session.id)
            self._db.commit()
            logger.info(
                "User logged out",
                extra={"user_id": str(user_id), "session_id": str(session_id)},
            )

    def logout_all(self, *, user_id: uuid.UUID) -> None:
        """Revoke all active sessions for the user."""
        self._auth.revoke_all_user_sessions(user_id)
        self._db.commit()
        logger.info("All user sessions revoked", extra={"user_id": str(user_id)})

    def list_sessions(self, *, user_id: uuid.UUID) -> list[UserSession]:
        """List sessions owned by the authenticated user."""
        return self._auth.list_user_sessions(user_id)

    def revoke_user_session(self, *, session_id: uuid.UUID, user_id: uuid.UUID) -> None:
        """Revoke a specific session after validating ownership."""
        session = self._auth.get_session(session_id)
        if session is None or session.user_id != user_id:
            raise NotFoundError("Session not found.")
        self._auth.revoke_session(session.id)
        self._db.commit()

    def request_password_reset(self, email: str) -> str | None:
        """Generate a single-use password reset token if the account exists.

        Returns the raw reset token to the caller service (e.g., for email dispatch
        in future phases); HTTP responses must never expose it.
        """
        user = self._users.get_by_email(email)
        if user is None or not user.is_active or user.is_deleted:
            return None

        raw_token = generate_secure_token(32)
        expires_at = utc_now() + timedelta(
            minutes=self._settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
        )
        self._auth.create_password_reset_token(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=expires_at,
        )
        self._db.commit()
        logger.info("Password reset token issued", extra={"user_id": str(user.id)})
        return raw_token

    def confirm_password_reset(self, *, raw_token: str, new_password: str) -> None:
        """Validate a single-use reset token, update the password, and revoke sessions."""
        validate_password_strength(new_password)

        record = self._auth.get_password_reset_token_by_hash(hash_token(raw_token))
        if record is None or record.is_used:
            raise BadRequestError("Invalid or already used password reset token.")

        if ensure_utc(record.expires_at) <= utc_now():
            raise BadRequestError("Password reset token has expired.")

        user = self._users.get_by_id(record.user_id)
        if user is None or not user.is_active or user.is_deleted:
            raise BadRequestError("Account is not eligible for password reset.")

        self._auth.mark_password_reset_token_used(record)
        self._users.update_password(user, hashed_password=hash_password(new_password))
        self._auth.revoke_all_user_sessions(user.id)
        self._db.commit()
        logger.info("Password reset completed", extra={"user_id": str(user.id)})

    def _issue_token_pair(self, *, user: User, session_id: uuid.UUID) -> TokenPairResponse:
        """Create and persist a fresh access + refresh token pair for a session."""
        access_token = create_access_token(
            user_id=user.id,
            role=user.role,
            session_id=session_id,
            settings=self._settings,
        )
        raw_refresh, jti, refresh_expires = create_refresh_token(
            user_id=user.id,
            session_id=session_id,
            settings=self._settings,
        )
        self._auth.create_refresh_token(
            user_id=user.id,
            session_id=session_id,
            token_hash=hash_token(raw_refresh),
            jti=jti,
            expires_at=refresh_expires,
        )
        return TokenPairResponse(
            access_token=access_token,
            refresh_token=raw_refresh,
            expires_in=self._settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )
