"""Integration tests for Phase 4 Chat & Conversations API."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai import MockProvider, TaskRouter
from app.core.config import Settings


def _auth_headers(client: TestClient, email: str, username: str) -> dict[str, str]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "username": username, "password": "StrongPass123"},
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "StrongPass123"},
    )
    token = login.json()["tokens"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_conversation_multi_turn_and_user_isolation(
    app: FastAPI, client: TestClient, test_settings: Settings
) -> None:
    """Authenticated user holds a multi-turn chat; other users cannot access it."""
    mock_openai = MockProvider(provider_name="openai", response_text="Mocked NexusAI reply")
    app.state.task_router = TaskRouter(
        test_settings,
        providers={
            "gemini": MockProvider(provider_name="gemini"),
            "openai": mock_openai,
            "groq": MockProvider(provider_name="groq"),
            "huggingface": MockProvider(provider_name="huggingface"),
        },
    )

    alice_headers = _auth_headers(client, "alice_chat@example.com", "alice_chat")
    bob_headers = _auth_headers(client, "bob_chat@example.com", "bob_chat")

    # Unauthenticated access rejected
    assert client.get("/api/v1/conversations").status_code == 401

    # Create conversation
    created = client.post(
        "/api/v1/conversations",
        headers=alice_headers,
        json={"title": "New Conversation"},
    )
    assert created.status_code == 201
    conv_id = created.json()["id"]

    # Turn 1
    turn1 = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        headers=alice_headers,
        json={"content": "What is NexusAI?", "stream": False},
    )
    assert turn1.status_code == 200
    assert turn1.json()["assistant_message"]["content"] == "Mocked NexusAI reply"
    assert turn1.json()["assistant_message"]["provider"] == "openai"

    # Turn 2
    turn2 = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        headers=alice_headers,
        json={"content": "Tell me more", "stream": False},
    )
    assert turn2.status_code == 200

    # History contains 4 messages (2 user, 2 assistant)
    detail = client.get(f"/api/v1/conversations/{conv_id}", headers=alice_headers)
    assert detail.status_code == 200
    assert len(detail.json()["messages"]) == 4

    # Bob cannot read, message, or delete Alice's conversation
    assert client.get(f"/api/v1/conversations/{conv_id}", headers=bob_headers).status_code == 404
    assert (
        client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            headers=bob_headers,
            json={"content": "hijack", "stream": False},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/conversations/{conv_id}", headers=bob_headers).status_code == 404

    # Alice can list and delete her conversation
    listed = client.get("/api/v1/conversations", headers=alice_headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    # Alice can rename and search her conversation; Bob cannot rename it
    renamed = client.patch(
        f"/api/v1/conversations/{conv_id}",
        headers=alice_headers,
        json={"title": "Quantum Research"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Quantum Research"

    assert (
        client.patch(
            f"/api/v1/conversations/{conv_id}",
            headers=bob_headers,
            json={"title": "Bob Hijack"},
        ).status_code
        == 404
    )

    found = client.get("/api/v1/conversations?q=Quantum", headers=alice_headers)
    assert found.status_code == 200
    assert found.json()["total"] == 1

    not_found = client.get("/api/v1/conversations?q=Nonexistent", headers=alice_headers)
    assert not_found.status_code == 200
    assert not_found.json()["total"] == 0

    deleted = client.delete(f"/api/v1/conversations/{conv_id}", headers=alice_headers)
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/conversations/{conv_id}", headers=alice_headers).status_code == 404


def test_conversation_sse_streaming(
    app: FastAPI, client: TestClient, test_settings: Settings
) -> None:
    """Streaming message endpoint returns SSE events and persists full assistant reply."""
    mock_openai = MockProvider(provider_name="openai", response_text="Hello streamed world")
    app.state.task_router = TaskRouter(
        test_settings,
        providers={
            "gemini": MockProvider(provider_name="gemini"),
            "openai": mock_openai,
            "groq": MockProvider(provider_name="groq"),
            "huggingface": MockProvider(provider_name="huggingface"),
        },
    )

    headers = _auth_headers(client, "stream@example.com", "streamuser")
    conv_id = client.post("/api/v1/conversations", headers=headers, json={}).json()["id"]

    with client.stream(
        "POST",
        f"/api/v1/conversations/{conv_id}/messages",
        headers=headers,
        json={"content": "Stream this", "stream": True},
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        body = "".join(response.iter_text())

    assert "event: chunk" in body
    assert "event: done" in body

    detail = client.get(f"/api/v1/conversations/{conv_id}", headers=headers)
    messages = detail.json()["messages"]
    assert len(messages) == 2
    assert messages[1]["content"] == "Hello streamed world"
