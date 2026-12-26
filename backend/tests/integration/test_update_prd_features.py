"""Tests for NexusAI Update PRD: language rules, streaming attachments, rate limit, RAG, vision."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai import AIMessage, GeminiProvider, MockProvider, OpenAIProvider, TaskRouter
from app.ai.base import LLMResponse, StreamChunk
from app.core.config import Settings
from app.core.rate_limit import chat_rate_limiter
from app.db.base import Base
from app.main import create_app
from app.services.rag_service import chunk_text


class _CapturingMockProvider(MockProvider):
    """MockProvider that records the exact AIMessage sequence for assertions."""

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self.last_messages: list[AIMessage] = []

    async def generate(
        self,
        messages: Sequence[AIMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        self.last_messages = list(messages)
        return await super().generate(
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )

    async def stream(
        self,
        messages: Sequence[AIMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> AsyncIterator[StreamChunk]:
        self.last_messages = list(messages)
        async for chunk in super().stream(
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        ):
            yield chunk


def _auth_headers(client: TestClient, email: str, username: str) -> dict[str, str]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "username": username, "password": "StrongPass123"},
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "StrongPass123"},
    )
    return {"Authorization": f"Bearer {login.json()['tokens']['access_token']}"}


def test_language_rule_injected_across_60_multilingual_messages(
    app: FastAPI, client: TestClient, test_settings: Settings
) -> None:
    """System language instruction is present across 20 Hindi, 20 Hinglish, and 20 English turns."""
    capturing = _CapturingMockProvider(provider_name="openai", response_text="OK")
    app.state.task_router = TaskRouter(
        test_settings,
        providers={
            "gemini": MockProvider(provider_name="gemini"),
            "openai": capturing,
            "groq": MockProvider(provider_name="groq"),
            "huggingface": MockProvider(provider_name="huggingface"),
        },
    )
    headers = _auth_headers(client, "lang@example.com", "languser")
    conv_id = client.post("/api/v1/conversations", headers=headers, json={}).json()["id"]

    hindi_msgs = [f"रिकर्शन क्या है? प्रश्न {i}" for i in range(20)]
    hinglish_msgs = [f"recursion kya hota hai? sawal {i}" for i in range(20)]
    english_msgs = [f"What is recursion? question {i}" for i in range(20)]

    for idx, prompt in enumerate([*hindi_msgs, *hinglish_msgs, *english_msgs]):
        if idx % 15 == 0:
            chat_rate_limiter.reset()
        resp = client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            headers=headers,
            json={"content": prompt, "stream": False},
        )
        assert resp.status_code == 200
        sys_prompt = capturing.last_messages[0].content
        assert "Devanagari Hindi" in sys_prompt
        assert "Roman-script Hinglish" in sys_prompt
        assert "Keep code and technical terms in English" in sys_prompt
        if idx < 20:
            assert "Latest user message is in Devanagari Hindi" in sys_prompt
        elif idx < 40:
            assert "Latest user message is in Roman-script Hinglish" in sys_prompt
        else:
            assert "Latest user message is in English" in sys_prompt


def test_stream_message_receives_attachment_context_and_vision(
    app: FastAPI, client: TestClient, test_settings: Settings
) -> None:
    """Streaming mode passes both document RAG chunks and image data URLs to the model."""
    capturing = _CapturingMockProvider(provider_name="openai", response_text="Streamed with docs")
    app.state.task_router = TaskRouter(
        test_settings,
        providers={
            "gemini": MockProvider(provider_name="gemini"),
            "openai": capturing,
            "groq": MockProvider(provider_name="groq"),
            "huggingface": MockProvider(provider_name="huggingface"),
        },
    )
    headers = _auth_headers(client, "stream_att@example.com", "stream_att")

    doc_id = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("guide.txt", b"Secret deployment port is 9443.", "text/plain")},
    ).json()["id"]
    img_id = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("arch.png", b"\x89PNG\r\n\x1a\nimgbytes", "image/png")},
    ).json()["id"]

    conv_id = client.post("/api/v1/conversations", headers=headers, json={}).json()["id"]
    with client.stream(
        "POST",
        f"/api/v1/conversations/{conv_id}/messages",
        headers=headers,
        json={
            "content": "Which deployment port is in guide.txt?",
            "stream": True,
            "attachment_ids": [doc_id, img_id],
        },
    ) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())

    assert "event: done" in body
    assert "9443" in capturing.last_messages[0].content
    assert "[Source: guide.txt" in capturing.last_messages[0].content
    assert len(capturing.last_messages[-1].image_data_urls) == 1
    assert capturing.last_messages[-1].image_data_urls[0].startswith("data:image/png;base64,")


def test_per_user_chat_rate_limit(test_settings: Settings) -> None:
    """Chat endpoint enforces per-user rate limiting without affecting other users."""
    limited_settings = test_settings.model_copy(update={"CHAT_RATE_LIMIT_MAX_MESSAGES": 2})
    limited_app = create_app(limited_settings)
    limited_app.state.task_router = TaskRouter(
        limited_settings,
        providers={
            "gemini": MockProvider(provider_name="gemini"),
            "openai": MockProvider(provider_name="openai", response_text="ok"),
            "groq": MockProvider(provider_name="groq"),
            "huggingface": MockProvider(provider_name="huggingface"),
        },
    )

    with TestClient(limited_app, raise_server_exceptions=False) as limited_client:
        Base.metadata.create_all(bind=limited_app.state.engine)
        try:
            h1 = _auth_headers(limited_client, "rl1@example.com", "rl1")
            h2 = _auth_headers(limited_client, "rl2@example.com", "rl2")
            c1 = limited_client.post("/api/v1/conversations", headers=h1, json={}).json()["id"]
            c2 = limited_client.post("/api/v1/conversations", headers=h2, json={}).json()["id"]

            for _ in range(2):
                r = limited_client.post(
                    f"/api/v1/conversations/{c1}/messages",
                    headers=h1,
                    json={"content": "hi", "stream": False},
                )
                assert r.status_code == 200

            blocked = limited_client.post(
                f"/api/v1/conversations/{c1}/messages",
                headers=h1,
                json={"content": "3rd", "stream": False},
            )
            assert blocked.status_code == 429
            assert blocked.json()["error"]["code"] == "TOO_MANY_REQUESTS"

            # Second user still has full quota.
            other_ok = limited_client.post(
                f"/api/v1/conversations/{c2}/messages",
                headers=h2,
                json={"content": "hi", "stream": False},
            )
            assert other_ok.status_code == 200
        finally:
            Base.metadata.drop_all(bind=limited_app.state.engine)


def test_rag_retrieves_beyond_8000_chars_and_isolates_users(
    app: FastAPI, client: TestClient, test_settings: Settings
) -> None:
    """RAG chunks large docs (>8k chars), retrieves top-5 relevant chunks, and isolates users."""
    capturing = _CapturingMockProvider(provider_name="openai", response_text="Cited answer")
    app.state.task_router = TaskRouter(
        test_settings,
        providers={
            "gemini": MockProvider(provider_name="gemini"),
            "openai": capturing,
            "groq": MockProvider(provider_name="groq"),
            "huggingface": MockProvider(provider_name="huggingface"),
        },
    )

    alice_h = _auth_headers(client, "rag_alice@example.com", "rag_alice")
    bob_h = _auth_headers(client, "rag_bob@example.com", "rag_bob")

    # Build a >10,000 char document with unique facts at the end (previously truncated at 8,000).
    padding = "General filler paragraph about software engineering. " * 200
    facts = "\n".join(
        f"Fact {i}: Project NexusCode-{i} uses quantum_port_{7000 + i} for telemetry."
        for i in range(30)
    )
    large_doc = f"{padding}\n{facts}".encode()
    assert len(large_doc) > 10000
    assert len(chunk_text(large_doc.decode())) > 15

    up = client.post(
        "/api/v1/documents/upload",
        headers=alice_h,
        files={"file": ("telemetry_manual.txt", large_doc, "text/plain")},
    )
    assert up.status_code == 201

    alice_conv = client.post("/api/v1/conversations", headers=alice_h, json={}).json()["id"]
    for i in range(30):
        if i % 15 == 0:
            chat_rate_limiter.reset()
        resp = client.post(
            f"/api/v1/conversations/{alice_conv}/messages",
            headers=alice_h,
            json={"content": f"Which port does NexusCode-{i} use?", "stream": False},
        )
        assert resp.status_code == 200
        sys_prompt = capturing.last_messages[0].content
        assert "[Source: telemetry_manual.txt" in sys_prompt
        assert f"NexusCode-{i}" in sys_prompt

    # Bob must NOT receive Alice's chunks.
    bob_conv = client.post("/api/v1/conversations", headers=bob_h, json={}).json()["id"]
    bob_resp = client.post(
        f"/api/v1/conversations/{bob_conv}/messages",
        headers=bob_h,
        json={"content": "Which port does NexusCode-5 use?", "stream": False},
    )
    assert bob_resp.status_code == 200
    assert "telemetry_manual.txt" not in capturing.last_messages[0].content


@pytest.mark.asyncio
async def test_vision_payload_formatting_for_gemini_and_openai() -> None:
    """Gemini and OpenAI adapters serialize image_data_urls into multimodal payloads."""
    seen_gemini: dict[str, object] = {}
    seen_openai: dict[str, object] = {}

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        seen_gemini.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "Saw image"}]}}]},
        )

    def openai_handler(request: httpx.Request) -> httpx.Response:
        seen_openai.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Saw image"}}]},
        )

    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        DATABASE_URL="sqlite+pysqlite:///:memory:",
        GEMINI_API_KEY="test-gemini",
        OPENAI_API_KEY="test-openai",
    )
    msg = AIMessage(
        role="user",
        content="Describe this image",
        image_data_urls=["data:image/png;base64,aGVsbG8="],
    )

    g = GeminiProvider(settings, transport=httpx.MockTransport(gemini_handler))
    await g.generate([msg], model="gemini-flash-latest")
    g_parts = seen_gemini["contents"][0]["parts"]  # type: ignore[index]
    assert g_parts[1]["inline_data"]["mime_type"] == "image/png"

    o = OpenAIProvider(settings, transport=httpx.MockTransport(openai_handler))
    await o.generate([msg], model="gpt-4o")
    o_content = seen_openai["messages"][0]["content"]  # type: ignore[index]
    assert o_content[1]["type"] == "image_url"


def test_vision_unsupported_provider_returns_clear_error(
    app: FastAPI, client: TestClient, test_settings: Settings
) -> None:
    """When a provider rejects an image turn, API returns a clear VISION_NOT_SUPPORTED error."""
    failing = MockProvider(provider_name="openai", fail_times=10)
    app.state.task_router = TaskRouter(
        test_settings,
        providers={
            "gemini": MockProvider(provider_name="gemini", configured=False),
            "openai": failing,
            "groq": MockProvider(provider_name="groq", configured=False),
            "huggingface": MockProvider(provider_name="huggingface", configured=False),
        },
    )
    headers = _auth_headers(client, "vis_err@example.com", "vis_err")
    img_id = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("shot.png", b"\x89PNG\r\n\x1a\nimg", "image/png")},
    ).json()["id"]
    conv_id = client.post("/api/v1/conversations", headers=headers, json={}).json()["id"]

    resp = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        headers=headers,
        json={"content": "Read this image", "stream": False, "attachment_ids": [img_id]},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VISION_NOT_SUPPORTED"
