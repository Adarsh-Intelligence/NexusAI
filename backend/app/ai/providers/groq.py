"""Groq fast-inference provider adapter."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence

import httpx

from app.ai.base import (
    AIMessage,
    EmbeddingResponse,
    LLMProvider,
    LLMResponse,
    StreamChunk,
)
from app.ai.providers._http import post_openai_compatible_chat, stream_openai_compatible_chat
from app.core.config import AIProvider, Settings
from app.core.exceptions import ProviderExecutionError, ProviderNotConfiguredError

_GROQ_BASE_URL = "https://api.groq.com/openai/v1"


class GroqProvider(LLMProvider):
    """Adapter for Groq's OpenAI-compatible fast inference API."""

    provider_name: AIProvider = "groq"

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport

    def is_configured(self) -> bool:
        """Return True if GROQ_API_KEY is configured."""
        return self._settings.is_provider_configured("groq")

    def _require_api_key(self) -> str:
        secret = self._settings.GROQ_API_KEY
        if secret is None or not secret.get_secret_value().strip():
            raise ProviderNotConfiguredError("groq")
        return secret.get_secret_value()

    async def generate(
        self,
        messages: Sequence[AIMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        """Generate a fast-inference response using Groq."""
        api_key = self._require_api_key()
        return await post_openai_compatible_chat(
            provider="groq",
            endpoint_url=f"{_GROQ_BASE_URL}/chat/completions",
            api_key=api_key,
            messages=messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds or self._settings.AI_REQUEST_TIMEOUT_SECONDS,
            transport=self._transport,
        )

    def stream(
        self,
        messages: Sequence[AIMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> AsyncIterator[StreamChunk]:
        """Stream completion chunks from Groq."""
        api_key = self._require_api_key()
        return stream_openai_compatible_chat(
            provider="groq",
            endpoint_url=f"{_GROQ_BASE_URL}/chat/completions",
            api_key=api_key,
            messages=messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds or self._settings.AI_REQUEST_TIMEOUT_SECONDS,
            transport=self._transport,
        )

    async def embed(
        self,
        texts: Sequence[str],
        *,
        model: str,
        timeout_seconds: float | None = None,
    ) -> EmbeddingResponse:
        """Groq does not offer an embeddings endpoint."""
        del texts, model, timeout_seconds
        raise ProviderExecutionError(
            "AI provider 'groq' does not support embeddings.",
            status_code=400,
            code="PROVIDER_UNSUPPORTED_OPERATION",
        )
