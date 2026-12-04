"""Integration tests for AI provider status endpoint."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_providers_status_requires_auth_and_hides_secrets(client: TestClient) -> None:
    """GET /api/v1/providers/status requires JWT and returns safe status booleans."""
    unauth = client.get("/api/v1/providers/status")
    assert unauth.status_code == 401

    client.post(
        "/api/v1/auth/register",
        json={"email": "aiuser@example.com", "username": "aiuser", "password": "StrongPass123"},
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "aiuser@example.com", "password": "StrongPass123"},
    )
    token = login.json()["tokens"]["access_token"]

    resp = client.get(
        "/api/v1/providers/status",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert set(body["providers"].keys()) == {"gemini", "openai", "groq", "huggingface"}
    assert all(isinstance(v, bool) for v in body["providers"].values())
    assert len(body["task_routing"]) == 12
