"""Integration tests for Phase 2 Authentication & User Management."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.core.config import Settings
from app.db.base import Base
from app.main import create_app
from app.models.user import User, UserRole
from app.services.auth_service import AuthService


def _register_and_login(
    client: TestClient,
    *,
    email: str = "alice@example.com",
    username: str = "alice",
    password: str = "StrongPass123",
) -> dict[str, object]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "username": username,
            "password": password,
            "full_name": "Alice Doe",
        },
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": password},
    )
    assert login.status_code == 200
    result: dict[str, object] = login.json()
    return result


def test_register_duplicate_email_and_username(client: TestClient) -> None:
    """Registration rejects duplicate email or username with 409 Conflict."""
    _register_and_login(client, email="dup@example.com", username="dupuser")

    dup_email = client.post(
        "/api/v1/auth/register",
        json={"email": "dup@example.com", "username": "otheruser", "password": "StrongPass123"},
    )
    assert dup_email.status_code == 409
    assert dup_email.json()["error"]["code"] == "CONFLICT"

    dup_username = client.post(
        "/api/v1/auth/register",
        json={"email": "other@example.com", "username": "dupuser", "password": "StrongPass123"},
    )
    assert dup_username.status_code == 409


def test_login_by_username_and_failed_login_lockout(
    client: TestClient, test_settings: Settings
) -> None:
    """Users can log in by username, and repeated failures lock the account."""
    _register_and_login(client, email="bob@example.com", username="bobuser")

    ok = client.post(
        "/api/v1/auth/login",
        json={"identifier": "bobuser", "password": "StrongPass123"},
    )
    assert ok.status_code == 200

    for _ in range(test_settings.AUTH_MAX_FAILED_LOGINS):
        bad = client.post(
            "/api/v1/auth/login",
            json={"identifier": "bobuser", "password": "WrongPassword1"},
        )
        assert bad.status_code == 401

    locked = client.post(
        "/api/v1/auth/login",
        json={"identifier": "bobuser", "password": "StrongPass123"},
    )
    assert locked.status_code == 401
    assert "locked" in locked.json()["error"]["message"].lower()


def test_refresh_token_rotation_and_reuse_detection(client: TestClient) -> None:
    """Rotating a refresh token invalidates the old one; reusing it revokes the session."""
    auth_data = _register_and_login(client)
    tokens = auth_data["tokens"]
    assert isinstance(tokens, dict)
    access_1 = tokens["access_token"]
    refresh_1 = tokens["refresh_token"]

    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert rotated.status_code == 200
    refresh_2 = rotated.json()["refresh_token"]
    assert refresh_2 != refresh_1

    # Reusing the old refresh token must fail AND revoke the session.
    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert reused.status_code == 401

    me_after_reuse = client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {access_1}"},
    )
    assert me_after_reuse.status_code == 401


def test_logout_and_session_ownership(client: TestClient) -> None:
    """Logout revokes the current session and users cannot revoke another user's session."""
    alice_data = _register_and_login(client, email="a@example.com", username="alice_s")
    bob_data = _register_and_login(client, email="b@example.com", username="bob_s")

    alice_token = alice_data["tokens"]["access_token"]  # type: ignore[index]
    bob_token = bob_data["tokens"]["access_token"]  # type: ignore[index]

    sessions_resp = client.get(
        "/api/v1/auth/sessions",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert sessions_resp.status_code == 200
    alice_session_id = sessions_resp.json()[0]["id"]

    # Bob cannot revoke Alice's session.
    cross_revoke = client.delete(
        f"/api/v1/auth/sessions/{alice_session_id}",
        headers={"Authorization": f"Bearer {bob_token}"},
    )
    assert cross_revoke.status_code == 404

    # Alice logs out -> access token becomes invalid immediately.
    logout_resp = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert logout_resp.status_code == 200

    me_resp = client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert me_resp.status_code == 401


def test_profile_update_change_password_deactivate_and_delete(client: TestClient) -> None:
    """Authenticated user can update profile, change password, deactivate, and delete."""
    auth_data = _register_and_login(client, email="carol@example.com", username="carol")
    access_token = auth_data["tokens"]["access_token"]  # type: ignore[index]
    headers = {"Authorization": f"Bearer {access_token}"}

    me = client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "carol@example.com"
    assert "hashed_password" not in me.json()

    updated = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={"username": "carol_updated", "full_name": "Carol Updated"},
    )
    assert updated.status_code == 200
    assert updated.json()["username"] == "carol_updated"

    changed = client.post(
        "/api/v1/users/me/change-password",
        headers=headers,
        json={"current_password": "StrongPass123", "new_password": "NewStrongPass456"},
    )
    assert changed.status_code == 200

    # Changing password revokes active sessions.
    assert client.get("/api/v1/users/me", headers=headers).status_code == 401

    relogin = client.post(
        "/api/v1/auth/login",
        json={"identifier": "carol@example.com", "password": "NewStrongPass456"},
    )
    assert relogin.status_code == 200
    new_headers = {"Authorization": f"Bearer {relogin.json()['tokens']['access_token']}"}

    # Deactivate blocks further access and login.
    deact = client.post("/api/v1/users/me/deactivate", headers=new_headers)
    assert deact.status_code == 200
    assert client.get("/api/v1/users/me", headers=new_headers).status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"identifier": "carol@example.com", "password": "NewStrongPass456"},
        ).status_code
        == 401
    )


def test_account_soft_delete(client: TestClient) -> None:
    """Soft-deleted user cannot access protected routes or log in again."""
    auth_data = _register_and_login(client, email="del@example.com", username="deluser")
    headers = {"Authorization": f"Bearer {auth_data['tokens']['access_token']}"}  # type: ignore[index]

    deleted = client.delete("/api/v1/users/me", headers=headers)
    assert deleted.status_code == 200
    assert client.get("/api/v1/users/me", headers=headers).status_code == 401


def test_password_reset_flow_and_reuse_prevention(
    app: FastAPI, client: TestClient, test_settings: Settings
) -> None:
    """Password reset token works once, updates password, and cannot be reused."""
    _register_and_login(client, email="reset@example.com", username="resetuser")

    # Public endpoint never leaks token or account existence.
    public_req = client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": "nonexistent@example.com"},
    )
    assert public_req.status_code == 200

    with app.state.session_factory() as db:
        raw_token = AuthService(db, test_settings).request_password_reset("reset@example.com")
    assert raw_token is not None

    confirm = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": raw_token, "new_password": "ResetPassword999"},
    )
    assert confirm.status_code == 200

    # Reusing the same reset token must fail.
    reuse = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": raw_token, "new_password": "AnotherPassword888"},
    )
    assert reuse.status_code == 400

    login_new = client.post(
        "/api/v1/auth/login",
        json={"identifier": "reset@example.com", "password": "ResetPassword999"},
    )
    assert login_new.status_code == 200


def test_rbac_admin_endpoint_enforcement(app: FastAPI, client: TestClient) -> None:
    """Regular users receive 403 on admin endpoints; admins receive 200."""
    user_data = _register_and_login(client, email="user@example.com", username="normaluser")
    user_token = user_data["tokens"]["access_token"]  # type: ignore[index]

    forbidden = client.get(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN"

    # Promote user to admin in DB and log in again.
    with app.state.session_factory() as db:
        db.execute(
            update(User).where(User.username == "normaluser").values(role=UserRole.ADMIN.value)
        )
        db.commit()

    admin_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "normaluser", "password": "StrongPass123"},
    )
    admin_token = admin_login.json()["tokens"]["access_token"]

    allowed = client.get(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert allowed.status_code == 200
    assert allowed.json()["total"] == 1


def test_auth_rate_limiting(test_settings: Settings) -> None:
    """Exceeding AUTH_RATE_LIMIT_MAX_ATTEMPTS returns 429 TOO_MANY_REQUESTS."""
    limited_settings = test_settings.model_copy(update={"AUTH_RATE_LIMIT_MAX_ATTEMPTS": 2})
    limited_app = create_app(limited_settings)

    with TestClient(limited_app, raise_server_exceptions=False) as limited_client:
        Base.metadata.create_all(bind=limited_app.state.engine)
        try:
            for _ in range(2):
                resp = limited_client.post(
                    "/api/v1/auth/login",
                    json={"identifier": "nobody", "password": "wrong"},
                )
                assert resp.status_code == 401

            throttled = limited_client.post(
                "/api/v1/auth/login",
                json={"identifier": "nobody", "password": "wrong"},
            )
            assert throttled.status_code == 429
            assert throttled.json()["error"]["code"] == "TOO_MANY_REQUESTS"
        finally:
            Base.metadata.drop_all(bind=limited_app.state.engine)
