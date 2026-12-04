"""Unit tests for the Phase 3 AI Provider Layer and TaskRouter."""

from __future__ import annotations

import json

import httpx
import pytest

from app.ai import (
    AIMessage,
    GeminiProvider,
    GroqProvider,
    HuggingFaceProvider,
    MockProvider,
    OpenAIProvider,
    TaskRouter,
)
from app.core.config import AIProvider, Settings
from app.core.exceptions import ProviderExecutionError, ProviderNotConfiguredError


def _ai_settings(
    *,
    gemini_key: str | None = "test-gemini",
    openai_key: str | None = "test-openai",
    groq_key: str | None = "test-groq",
    hf_token: str | None = "test-hf",
) -> Settings:
    return Settings(
        _env_file=None,
        APP_ENV="test",
        DATABASE_URL="sqlite+pysqlite:///:memory:",
        GEMINI_API_KEY=gemini_key,
        OPENAI_API_KEY=openai_key,
        GROQ_API_KEY=groq_key,
        HF_TOKEN=hf_token,
        AI_MAX_RETRIES=2,
        AI_RETRY_BACKOFF_SECONDS=0.0,
    )


@pytest.mark.asyncio
async def test_mock_provider_generate_stream_and_embed() -> None:
    """MockProvider supports generate, stream, and embed without network calls."""
    mock = MockProvider(response_text="Hello NexusAI world")
    messages = [AIMessage(role="user", content="Hi")]

    resp = await mock.generate(messages, model="mock-model")
    assert resp.content == "Hello NexusAI world"
    assert resp.usage.total_tokens > 0

    chunks = [chunk async for chunk in mock.stream(messages, model="mock-model")]
    assert "".join(c.delta for c in chunks) == "Hello NexusAI world"
    assert chunks[-1].done is True

    emb = await mock.embed(["doc 1", "doc 2"], model="mock-embed")
    assert len(emb.embeddings) == 2
    assert emb.dimensions == 8


@pytest.mark.asyncio
async def test_task_router_retries_then_succeeds() -> None:
    """TaskRouter retries transient failures and succeeds within AI_MAX_RETRIES."""
    settings = _ai_settings()
    flaky_gemini = MockProvider(provider_name="gemini", fail_times=2, response_text="Recovered")
    router = TaskRouter(
        settings,
        providers={
            "gemini": flaky_gemini,
            "openai": MockProvider(provider_name="openai"),
            "groq": MockProvider(provider_name="groq"),
            "huggingface": MockProvider(provider_name="huggingface"),
        },
    )

    resp = await router.generate_for_task(
        "planner",
        [AIMessage(role="user", content="Plan research")],
        allow_fallback=False,
    )
    assert resp.content == "Recovered"
    assert flaky_gemini.calls == 3


@pytest.mark.asyncio
async def test_task_router_falls_back_when_primary_fails() -> None:
    """TaskRouter falls back to a configured alternate provider when primary exhausts retries."""
    settings = _ai_settings()
    failing_gemini = MockProvider(provider_name="gemini", fail_times=10)
    backup_openai = MockProvider(provider_name="openai", response_text="Backup OpenAI answer")

    router = TaskRouter(
        settings,
        providers={
            "gemini": failing_gemini,
            "openai": backup_openai,
            "groq": MockProvider(provider_name="groq"),
            "huggingface": MockProvider(provider_name="huggingface"),
        },
    )

    resp = await router.generate_for_task(
        "planner",
        [AIMessage(role="user", content="Plan research")],
        allow_fallback=True,
    )
    assert resp.provider == "openai"
    assert resp.content == "Backup OpenAI answer"


@pytest.mark.asyncio
async def test_missing_api_key_raises_only_when_provider_used() -> None:
    """Calling an unconfigured provider raises ProviderNotConfiguredError."""
    settings = _ai_settings(gemini_key=None, openai_key=None, groq_key="test-groq", hf_token=None)
    router = TaskRouter(settings)

    assert router.get_provider_status() == {
        "gemini": False,
        "openai": False,
        "groq": True,
        "huggingface": False,
    }

    with pytest.raises(ProviderNotConfiguredError) as exc_info:
        await router.generate_for_task(
            "planner",
            [AIMessage(role="user", content="Plan")],
            allow_fallback=False,
        )
    assert exc_info.value.code == "PROVIDER_NOT_CONFIGURED"


@pytest.mark.asyncio
async def test_gemini_adapter_http_parsing() -> None:
    """GeminiProvider parses generateContent and batchEmbedContents responses."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == "test-gemini"
        if "batchEmbedContents" in str(request.url):
            return httpx.Response(200, json={"embeddings": [{"values": [0.1, 0.2, 0.3]}]})
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Gemini OK"}]}}],
                "usageMetadata": {
                    "promptTokenCount": 5,
                    "candidatesTokenCount": 2,
                    "totalTokenCount": 7,
                },
            },
        )

    provider = GeminiProvider(_ai_settings(), transport=httpx.MockTransport(handler))
    resp = await provider.generate(
        [AIMessage(role="system", content="Sys"), AIMessage(role="user", content="Hi")],
        model="gemini-2.5-flash",
    )
    assert resp.content == "Gemini OK"
    assert resp.usage.total_tokens == 7

    emb = await provider.embed(["hello"], model="text-embedding-004")
    assert emb.dimensions == 3
    assert emb.embeddings == [[0.1, 0.2, 0.3]]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("provider_cls", "expected_name"),
    [
        (OpenAIProvider, "openai"),
        (GroqProvider, "groq"),
        (HuggingFaceProvider, "huggingface"),
    ],
)
async def test_openai_compatible_adapters_http_parsing(
    provider_cls: type[OpenAIProvider] | type[GroqProvider] | type[HuggingFaceProvider],
    expected_name: AIProvider,
) -> None:
    """OpenAI, Groq, and HuggingFace adapters parse chat completions and normalize errors."""

    def handler(request: httpx.Request) -> httpx.Response:
        if "rate-limit" in request.content.decode("utf-8"):
            return httpx.Response(429, json={"error": "rate limited"})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": f"{expected_name} reply"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
            },
        )

    provider = provider_cls(_ai_settings(), transport=httpx.MockTransport(handler))
    resp = await provider.generate(
        [AIMessage(role="user", content="hello")],
        model="test-model",
    )
    assert resp.provider == expected_name
    assert resp.content == f"{expected_name} reply"
    assert resp.usage.total_tokens == 5

    with pytest.raises(ProviderExecutionError) as exc_info:
        await provider.generate([AIMessage(role="user", content="rate-limit")], model="test-model")
    assert exc_info.value.code == "PROVIDER_RATE_LIMITED"


@pytest.mark.asyncio
async def test_huggingface_embed_parsing() -> None:
    """HuggingFaceProvider parses feature-extraction embedding responses."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=json.dumps([[0.5, 0.6], [0.7, 0.8]]))

    provider = HuggingFaceProvider(_ai_settings(), transport=httpx.MockTransport(handler))
    emb = await provider.embed(["a", "b"], model="BAAI/bge-large-en-v1.5")
    assert emb.dimensions == 2
    assert emb.embeddings == [[0.5, 0.6], [0.7, 0.8]]
