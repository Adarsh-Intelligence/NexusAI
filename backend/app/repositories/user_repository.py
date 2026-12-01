"""Data access repository for User entities."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.user import User, UserRole, utc_now


class UserRepository:
    """Repository encapsulating database operations for users."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, user_id: uuid.UUID) -> User | None:
        """Fetch a non-deleted user by primary key."""
        stmt = select(User).where(User.id == user_id, User.is_deleted.is_(False))
        return self._db.scalar(stmt)

    def get_by_email(self, email: str) -> User | None:
        """Fetch a non-deleted user by normalized email."""
        normalized = email.strip().lower()
        stmt = select(User).where(User.email == normalized, User.is_deleted.is_(False))
        return self._db.scalar(stmt)

    def get_by_username(self, username: str) -> User | None:
        """Fetch a non-deleted user by username."""
        cleaned = username.strip()
        stmt = select(User).where(User.username == cleaned, User.is_deleted.is_(False))
        return self._db.scalar(stmt)

    def get_by_identifier(self, identifier: str) -> User | None:
        """Fetch a non-deleted user by email or username."""
        cleaned = identifier.strip()
        if "@" in cleaned:
            return self.get_by_email(cleaned)
        return self.get_by_username(cleaned)

    def create(
        self,
        *,
        email: str,
        username: str,
        hashed_password: str,
        full_name: str | None = None,
        role: UserRole = UserRole.USER,
    ) -> User:
        """Persist a new user record."""
        user = User(
            email=email.strip().lower(),
            username=username.strip(),
            full_name=full_name.strip() if full_name else None,
            hashed_password=hashed_password,
            role=role.value,
        )
        self._db.add(user)
        self._db.flush()
        return user

    def update_profile(
        self,
        user: User,
        *,
        username: str | None = None,
        full_name: str | None = None,
    ) -> User:
        """Update editable profile fields."""
        if username is not None:
            user.username = username.strip()
        if full_name is not None:
            user.full_name = full_name.strip() or None
        user.updated_at = utc_now()
        self._db.flush()
        return user

    def update_password(self, user: User, *, hashed_password: str) -> User:
        """Update a user's password hash."""
        user.hashed_password = hashed_password
        user.failed_login_attempts = 0
        user.locked_until = None
        user.updated_at = utc_now()
        self._db.flush()
        return user

    def record_failed_login(
        self,
        user: User,
        *,
        max_attempts: int,
        lockout_until: datetime,
    ) -> User:
        """Increment failed login counter and lock account if threshold is reached."""
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= max_attempts:
            user.locked_until = lockout_until
        user.updated_at = utc_now()
        self._db.flush()
        return user

    def reset_failed_logins(self, user: User) -> User:
        """Reset failed login counter and clear lockout state."""
        if user.failed_login_attempts > 0 or user.locked_until is not None:
            user.failed_login_attempts = 0
            user.locked_until = None
            user.updated_at = utc_now()
            self._db.flush()
        return user

    def deactivate(self, user: User) -> User:
        """Deactivate a user account without deleting it."""
        user.is_active = False
        user.updated_at = utc_now()
        self._db.flush()
        return user

    def soft_delete(self, user: User) -> User:
        """Soft-delete a user account and deactivate it."""
        now = utc_now()
        user.is_active = False
        user.is_deleted = True
        user.deleted_at = now
        user.updated_at = now
        self._db.flush()
        return user

    def list_users(self, *, limit: int = 50, offset: int = 0) -> tuple[list[User], int]:
        """Return a paginated list of non-deleted users and total count."""
        base_filter = User.is_deleted.is_(False)
        total_stmt = select(func.count()).select_from(User).where(base_filter)
        total = int(self._db.scalar(total_stmt) or 0)

        items_stmt = (
            select(User)
            .where(base_filter)
            .order_by(User.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list(self._db.scalars(items_stmt).all())
        return items, total
