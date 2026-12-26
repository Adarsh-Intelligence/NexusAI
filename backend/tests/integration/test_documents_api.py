"""Integration tests for document/image upload and chat attachment context."""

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


def test_upload_document_image_and_attach_to_chat(
    app: FastAPI, client: TestClient, test_settings: Settings
) -> None:
    """Users can upload docs/images, attach them to chat, and other users cannot access them."""
    mock_openai = MockProvider(provider_name="openai", response_text="Analyzed attachment")
    app.state.task_router = TaskRouter(
        test_settings,
        providers={
            "gemini": MockProvider(provider_name="gemini"),
            "openai": mock_openai,
            "groq": MockProvider(provider_name="groq"),
            "huggingface": MockProvider(provider_name="huggingface"),
        },
    )

    alice_h = _auth_headers(client, "doc_alice@example.com", "doc_alice")
    bob_h = _auth_headers(client, "doc_bob@example.com", "doc_bob")

    # Upload text document
    doc_resp = client.post(
        "/api/v1/documents/upload",
        headers=alice_h,
        files={"file": ("notes.txt", b"NexusAI uses FastAPI and Qdrant.", "text/plain")},
    )
    assert doc_resp.status_code == 201
    doc_data = doc_resp.json()
    assert doc_data["is_image"] is False
    assert "FastAPI" in (doc_data["text_preview"] or "")

    # Upload image
    img_resp = client.post(
        "/api/v1/documents/upload",
        headers=alice_h,
        files={"file": ("diagram.png", b"\x89PNG\r\n\x1a\nfakeimg", "image/png")},
    )
    assert img_resp.status_code == 201
    assert img_resp.json()["is_image"] is True

    # Unsupported extension rejected
    bad_resp = client.post(
        "/api/v1/documents/upload",
        headers=alice_h,
        files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
    )
    assert bad_resp.status_code == 400

    # Attach document & image to a chat message
    conv_id = client.post("/api/v1/conversations", headers=alice_h, json={}).json()["id"]
    chat_resp = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        headers=alice_h,
        json={
            "content": "Summarize these files",
            "stream": False,
            "attachment_ids": [doc_data["id"], img_resp.json()["id"]],
        },
    )
    assert chat_resp.status_code == 200
    assert "notes.txt" in chat_resp.json()["user_message"]["content"]
    assert chat_resp.json()["assistant_message"]["content"] == "Analyzed attachment"

    # Bob cannot view or delete Alice's document
    assert client.get(f"/api/v1/documents/{doc_data['id']}", headers=bob_h).status_code == 404
    assert client.delete(f"/api/v1/documents/{doc_data['id']}", headers=bob_h).status_code == 404

    # Alice can inspect status, list, and delete her document
    status_resp = client.get(f"/api/v1/documents/{doc_data['id']}", headers=alice_h)
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "ready"
    listed = client.get("/api/v1/documents", headers=alice_h)
    assert listed.status_code == 200
    assert listed.json()["total"] == 2
    assert client.delete(f"/api/v1/documents/{doc_data['id']}", headers=alice_h).status_code == 200
