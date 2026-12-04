"""OpenAI provider adapter."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from app.ai.base import (
    AIMessage,
    EmbeddingResponse,
    LLMProvider,
    LLMResponse,
    StreamChunk,
)
from app.ai.providers._http import (
    post_openai_compatible_chat,
    raise_for_provider_status,
    stream_openai_compatible_chat,
)
from app.core.config import AIProvider, Settings
from app.core.exceptions import ProviderExecutionError, ProviderNotConfiguredError

_OPENAI_BASE_URL = "https://api.openai.com/v1"


class OpenAIProvider(LLMProvider):
    """Adapter for OpenAI Chat Completions and Embeddings APIs."""

    provider_name: AIProvider = "openai"

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport

    def is_configured(self) -> bool:
        """Return True if OPENAI_API_KEY is configured."""
        return self._settings.is_provider_configured("openai")

    def _require_api_key(self) -> str:
        secret = self._settings.OPENAI_API_KEY
        if secret is None or not secret.get_secret_value().strip():
            raise ProviderNotConfiguredError("openai")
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
        """Generate a completion using OpenAI Chat Completions."""
        api_key = self._require_api_key()
        return await post_openai_compatible_chat(
            provider="openai",
            endpoint_url=f"{_OPENAI_BASE_URL}/chat/completions",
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
        """Stream completion chunks from OpenAI."""
        api_key = self._require_api_key()
        return stream_openai_compatible_chat(
            provider="openai",
            endpoint_url=f"{_OPENAI_BASE_URL}/chat/completions",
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
        """Generate embeddings via OpenAI Embeddings API."""
        api_key = self._require_api_key()
        timeout = timeout_seconds or self._settings.AI_REQUEST_TIMEOUT_SECONDS
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        payload = {"model": model, "input": list(texts)}

        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                response = await client.post(
                    f"{_OPENAI_BASE_URL}/embeddings", headers=headers, json=payload
                )
        except httpx.HTTPError as exc:
            raise ProviderExecutionError(
                f"AI provider 'openai' embed failed: {type(exc).__name__}."
            ) from exc

        raise_for_provider_status(response, "openai")
        data: dict[str, Any] = response.json()
        vectors = [
            [float(val) for val in item.get("embedding", [])]
            for item in (data.get("data") or [])
            if isinstance(item, dict)
        ]
        dimensions = len(vectors[0]) if vectors else 0
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return EmbeddingResponse(
            embeddings=vectors,
            provider="openai",
            model=model,
            dimensions=dimensions,
            latency_ms=latency_ms,
        )
