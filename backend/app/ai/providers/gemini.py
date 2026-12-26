"""Google Gemini AI provider adapter."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from app.ai.base import (
    AIMessage,
    EmbeddingResponse,
    LLMProvider,
    LLMResponse,
    LLMUsage,
    StreamChunk,
)
from app.ai.providers._http import raise_for_provider_status
from app.core.config import AIProvider, Settings
from app.core.exceptions import ProviderExecutionError, ProviderNotConfiguredError

_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider(LLMProvider):
    """Adapter for Google Gemini REST API (`generateContent`, `streamGenerateContent`, `embed`)."""

    provider_name: AIProvider = "gemini"

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport

    def is_configured(self) -> bool:
        """Return True if GEMINI_API_KEY is configured."""
        return self._settings.is_provider_configured("gemini")

    def _require_api_key(self) -> str:
        secret = self._settings.GEMINI_API_KEY
        if secret is None or not secret.get_secret_value().strip():
            raise ProviderNotConfiguredError("gemini")
        return secret.get_secret_value()

    @staticmethod
    def _build_payload(
        messages: Sequence[AIMessage],
        *,
        temperature: float,
        max_tokens: int | None,
    ) -> dict[str, Any]:
        system_parts: list[str] = []
        contents: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "system":
                system_parts.append(msg.content)
            else:
                role = "model" if msg.role == "assistant" else "user"
                parts: list[dict[str, Any]] = [{"text": msg.content}]
                for data_url in msg.image_data_urls:
                    if data_url.startswith("data:") and ";base64," in data_url:
                        header, b64_data = data_url.split(";base64,", 1)
                        mime_type = header[5:] or "image/png"
                        parts.append({"inline_data": {"mime_type": mime_type, "data": b64_data}})
                contents.append({"role": role, "parts": parts})

        generation_config: dict[str, Any] = {"temperature": temperature}
        if max_tokens is not None:
            generation_config["maxOutputTokens"] = max_tokens

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": generation_config,
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        return payload

    async def generate(
        self,
        messages: Sequence[AIMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        """Generate a response via Gemini `generateContent`."""
        api_key = self._require_api_key()
        timeout = timeout_seconds or self._settings.AI_REQUEST_TIMEOUT_SECONDS
        url = f"{_GEMINI_BASE_URL}/models/{model}:generateContent"
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
        payload = self._build_payload(messages, temperature=temperature, max_tokens=max_tokens)

        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                response = await client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderExecutionError(
                f"AI provider 'gemini' request failed: {type(exc).__name__}."
            ) from exc

        raise_for_provider_status(response, "gemini")
        data: dict[str, Any] = response.json()
        candidates = data.get("candidates") or []
        text = ""
        if candidates and isinstance(candidates[0], dict):
            parts = (candidates[0].get("content") or {}).get("parts") or []
            text = "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict))

        raw_usage = data.get("usageMetadata") or {}
        usage = LLMUsage(
            prompt_tokens=int(raw_usage.get("promptTokenCount") or 0),
            completion_tokens=int(raw_usage.get("candidatesTokenCount") or 0),
            total_tokens=int(raw_usage.get("totalTokenCount") or 0),
        )
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return LLMResponse(
            content=text,
            provider="gemini",
            model=model,
            usage=usage,
            latency_ms=latency_ms,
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
        """Stream response chunks via Gemini `streamGenerateContent?alt=sse`."""
        api_key = self._require_api_key()
        timeout = timeout_seconds or self._settings.AI_REQUEST_TIMEOUT_SECONDS
        url = f"{_GEMINI_BASE_URL}/models/{model}:streamGenerateContent?alt=sse"
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
        payload = self._build_payload(messages, temperature=temperature, max_tokens=max_tokens)

        try:
            async with (
                httpx.AsyncClient(timeout=timeout, transport=self._transport) as client,
                client.stream("POST", url, headers=headers, json=payload) as response,
            ):
                raise_for_provider_status(response, "gemini")
                async for line in response.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    raw_data = line[5:].strip()
                    if not raw_data:
                        continue
                    chunk_json: dict[str, Any] = json.loads(raw_data)
                    candidates = chunk_json.get("candidates") or []
                    if candidates and isinstance(candidates[0], dict):
                        parts = (candidates[0].get("content") or {}).get("parts") or []
                        text = "".join(
                            str(p.get("text") or "") for p in parts if isinstance(p, dict)
                        )
                        if text:
                            yield StreamChunk(
                                delta=text,
                                provider="gemini",
                                model=model,
                                done=False,
                            )
            yield StreamChunk(delta="", provider="gemini", model=model, done=True)
        except httpx.HTTPError as exc:
            raise ProviderExecutionError(
                f"AI provider 'gemini' streaming failed: {type(exc).__name__}."
            ) from exc

    async def embed(
        self,
        texts: Sequence[str],
        *,
        model: str,
        timeout_seconds: float | None = None,
    ) -> EmbeddingResponse:
        """Generate embeddings via Gemini `batchEmbedContents`."""
        api_key = self._require_api_key()
        timeout = timeout_seconds or self._settings.AI_REQUEST_TIMEOUT_SECONDS
        url = f"{_GEMINI_BASE_URL}/models/{model}:batchEmbedContents"
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
        payload = {
            "requests": [
                {"model": f"models/{model}", "content": {"parts": [{"text": text}]}}
                for text in texts
            ]
        }

        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                response = await client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderExecutionError(
                f"AI provider 'gemini' embed failed: {type(exc).__name__}."
            ) from exc

        raise_for_provider_status(response, "gemini")
        data: dict[str, Any] = response.json()
        raw_embeddings = data.get("embeddings") or []
        vectors = [
            [float(val) for val in item.get("values", [])]
            for item in raw_embeddings
            if isinstance(item, dict)
        ]
        dimensions = len(vectors[0]) if vectors else 0
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return EmbeddingResponse(
            embeddings=vectors,
            provider="gemini",
            model=model,
            dimensions=dimensions,
            latency_ms=latency_ms,
        )
