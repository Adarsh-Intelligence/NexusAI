"""Hugging Face Inference Router provider adapter."""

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

_HF_CHAT_URL = "https://router.huggingface.co/v1/chat/completions"
_HF_EMBED_BASE_URL = "https://router.huggingface.co/hf-inference/models"


class HuggingFaceProvider(LLMProvider):
    """Adapter for Hugging Face Inference Router (chat and feature-extraction embeddings)."""

    provider_name: AIProvider = "huggingface"

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport

    def is_configured(self) -> bool:
        """Return True if HF_TOKEN is configured."""
        return self._settings.is_provider_configured("huggingface")

    def _require_token(self) -> str:
        secret = self._settings.HF_TOKEN
        if secret is None or not secret.get_secret_value().strip():
            raise ProviderNotConfiguredError("huggingface")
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
        """Generate a response using Hugging Face's OpenAI-compatible router."""
        token = self._require_token()
        return await post_openai_compatible_chat(
            provider="huggingface",
            endpoint_url=_HF_CHAT_URL,
            api_key=token,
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
        """Stream chat chunks from Hugging Face Inference Router."""
        token = self._require_token()
        return stream_openai_compatible_chat(
            provider="huggingface",
            endpoint_url=_HF_CHAT_URL,
            api_key=token,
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
        """Generate dense embeddings via Hugging Face feature-extraction pipeline."""
        token = self._require_token()
        timeout = timeout_seconds or self._settings.AI_REQUEST_TIMEOUT_SECONDS
        url = f"{_HF_EMBED_BASE_URL}/{model}/pipeline/feature-extraction"
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        payload = {"inputs": list(texts)}

        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                response = await client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderExecutionError(
                f"AI provider 'huggingface' embed failed: {type(exc).__name__}."
            ) from exc

        raise_for_provider_status(response, "huggingface")
        raw: Any = response.json()
        vectors: list[list[float]] = []
        if isinstance(raw, list) and raw:
            if isinstance(raw[0], (int, float)):
                vectors = [[float(x) for x in raw]]
            elif isinstance(raw[0], list):
                vectors = [[float(x) for x in vec] for vec in raw]

        dimensions = len(vectors[0]) if vectors else 0
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return EmbeddingResponse(
            embeddings=vectors,
            provider="huggingface",
            model=model,
            dimensions=dimensions,
            latency_ms=latency_ms,
        )
