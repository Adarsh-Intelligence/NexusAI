"""Authentication, session management, and password recovery endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_app_settings,
    get_current_session_id,
    get_current_user,
    get_db,
    rate_limit_auth,
)
from app.core.config import Settings
from app.models.user import User
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    MessageResponse,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    RefreshTokenRequest,
    RegisterRequest,
    SessionResponse,
    TokenPairResponse,
)
from app.schemas.user import UserResponse
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_auth)],
    summary="Register a new user account",
)
def register(
    payload: RegisterRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> UserResponse:
    """Create a new user account."""
    user = AuthService(db, settings).register(payload)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limit_auth)],
    summary="Authenticate user and issue JWT tokens",
)
def login(
    payload: LoginRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AuthResponse:
    """Authenticate credentials and create a new session with access and refresh tokens."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("User-Agent")
    return AuthService(db, settings).login(
        payload,
        ip_address=ip_address,
        user_agent=user_agent,
    )


@router.post(
    "/refresh",
    response_model=TokenPairResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limit_auth)],
    summary="Rotate refresh token and issue new access token",
)
def refresh_tokens(
    payload: RefreshTokenRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> TokenPairResponse:
    """Rotate a valid refresh token and return a new token pair."""
    return AuthService(db, settings).refresh_tokens(payload.refresh_token)


@router.post(
    "/logout",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Logout and revoke current session",
)
def logout(
    current_user: Annotated[User, Depends(get_current_user)],
    session_id: Annotated[uuid.UUID, Depends(get_current_session_id)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> MessageResponse:
    """Revoke the current authenticated session."""
    AuthService(db, settings).logout(session_id=session_id, user_id=current_user.id)
    return MessageResponse(message="Logged out successfully.")


@router.post(
    "/logout-all",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Logout from all active sessions",
)
def logout_all(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> MessageResponse:
    """Revoke all active sessions belonging to the authenticated user."""
    AuthService(db, settings).logout_all(user_id=current_user.id)
    return MessageResponse(message="All sessions revoked successfully.")


@router.get(
    "/sessions",
    response_model=list[SessionResponse],
    status_code=status.HTTP_200_OK,
    summary="List current user's sessions",
)
def list_sessions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> list[SessionResponse]:
    """Return sessions owned by the authenticated user."""
    sessions = AuthService(db, settings).list_sessions(user_id=current_user.id)
    return [SessionResponse.model_validate(item) for item in sessions]


@router.delete(
    "/sessions/{session_id}",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke a specific session",
)
def revoke_session(
    session_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> MessageResponse:
    """Revoke a session owned by the authenticated user."""
    AuthService(db, settings).revoke_user_session(session_id=session_id, user_id=current_user.id)
    return MessageResponse(message="Session revoked successfully.")


@router.post(
    "/password-reset/request",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limit_auth)],
    summary="Request a password reset token",
)
def request_password_reset(
    payload: PasswordResetRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> MessageResponse:
    """Initiate password recovery without disclosing whether the email exists."""
    AuthService(db, settings).request_password_reset(payload.email)
    return MessageResponse(
        message=(
            "If an account with that email exists, password reset instructions have been issued."
        )
    )


@router.post(
    "/password-reset/confirm",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limit_auth)],
    summary="Confirm password reset using single-use token",
)
def confirm_password_reset(
    payload: PasswordResetConfirmRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> MessageResponse:
    """Complete password recovery using a valid single-use reset token."""
    AuthService(db, settings).confirm_password_reset(
        raw_token=payload.token,
        new_password=payload.new_password,
    )
    return MessageResponse(message="Password has been reset successfully.")
