"""Business logic for user profile and account management."""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError, ConflictError
from app.core.security import hash_password, validate_password_strength, verify_password
from app.models.user import User
from app.repositories.auth_repository import AuthRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user import ChangePasswordRequest, UpdateProfileRequest

logger = logging.getLogger(__name__)


class UserService:
    """Service managing user profile updates, password changes, and account lifecycle."""

    def __init__(self, db: Session) -> None:
        self._db = db
        self._users = UserRepository(db)
        self._auth = AuthRepository(db)

    def update_profile(self, user: User, payload: UpdateProfileRequest) -> User:
        """Update the authenticated user's username or full name."""
        if payload.username is not None and payload.username.strip() != user.username:
            existing = self._users.get_by_username(payload.username)
            if existing is not None and existing.id != user.id:
                raise ConflictError("This username is already taken.")

        updated = self._users.update_profile(
            user,
            username=payload.username,
            full_name=payload.full_name,
        )
        self._db.commit()
        self._db.refresh(updated)
        return updated

    def change_password(self, user: User, payload: ChangePasswordRequest) -> None:
        """Verify current password, set a new password hash, and revoke active sessions."""
        if not verify_password(payload.current_password, user.hashed_password):
            raise AuthenticationError("Current password is incorrect.")

        validate_password_strength(payload.new_password)
        self._users.update_password(user, hashed_password=hash_password(payload.new_password))
        self._auth.revoke_all_user_sessions(user.id)
        self._db.commit()
        logger.info("User changed password", extra={"user_id": str(user.id)})

    def deactivate_account(self, user: User) -> None:
        """Deactivate the user's account and revoke all active sessions."""
        self._users.deactivate(user)
        self._auth.revoke_all_user_sessions(user.id)
        self._db.commit()
        logger.info("User account deactivated", extra={"user_id": str(user.id)})

    def delete_account(self, user: User) -> None:
        """Soft-delete the user's account and revoke all active sessions."""
        self._users.soft_delete(user)
        self._auth.revoke_all_user_sessions(user.id)
        self._db.commit()
        logger.info("User account deleted", extra={"user_id": str(user.id)})

    def list_users(self, *, limit: int = 50, offset: int = 0) -> tuple[list[User], int]:
        """List users with pagination (intended for admin endpoints)."""
        return self._users.list_users(limit=limit, offset=offset)
