"""Shared HTTPX and OpenAI-compatible adapter helpers."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from app.ai.base import AIMessage, LLMResponse, LLMUsage, StreamChunk
from app.core.config import AIProvider
from app.core.exceptions import ProviderExecutionError


def raise_for_provider_status(response: httpx.Response, provider: AIProvider) -> None:
    """Map non-2xx provider HTTP responses to safe ProviderExecutionError instances."""
    if 200 <= response.status_code < 300:
        return
    if response.status_code == 429:
        raise ProviderExecutionError(
            f"AI provider '{provider}' rate limit exceeded.",
            status_code=429,
            code="PROVIDER_RATE_LIMITED",
        )
    if response.status_code in (401, 403):
        raise ProviderExecutionError(
            f"AI provider '{provider}' authentication failed.",
            status_code=502,
            code="PROVIDER_AUTH_ERROR",
        )
    raise ProviderExecutionError(
        f"AI provider '{provider}' returned HTTP {response.status_code}.",
        status_code=502,
        code="PROVIDER_ERROR",
    )


def _format_openai_messages(messages: Sequence[AIMessage]) -> list[dict[str, Any]]:
    formatted: list[dict[str, Any]] = []
    for m in messages:
        if m.image_data_urls and m.role == "user":
            content_parts: list[dict[str, Any]] = [{"type": "text", "text": m.content}]
            for url in m.image_data_urls:
                content_parts.append({"type": "image_url", "image_url": {"url": url}})
            formatted.append({"role": m.role, "content": content_parts})
        else:
            formatted.append({"role": m.role, "content": m.content})
    return formatted


async def post_openai_compatible_chat(
    *,
    provider: AIProvider,
    endpoint_url: str,
    api_key: str,
    messages: Sequence[AIMessage],
    model: str,
    temperature: float,
    max_tokens: int | None,
    timeout_seconds: float,
    transport: httpx.AsyncBaseTransport | None = None,
) -> LLMResponse:
    """Execute a non-streaming OpenAI-compatible chat completion request."""
    payload: dict[str, Any] = {
        "model": model,
        "messages": _format_openai_messages(messages),
        "temperature": temperature,
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    start = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds, transport=transport) as client:
            response = await client.post(endpoint_url, headers=headers, json=payload)
    except httpx.HTTPError as exc:
        raise ProviderExecutionError(
            f"AI provider '{provider}' request failed: {type(exc).__name__}."
        ) from exc

    raise_for_provider_status(response, provider)
    data: dict[str, Any] = response.json()
    choices = data.get("choices") or []
    content = ""
    if choices and isinstance(choices[0], dict):
        message = choices[0].get("message") or {}
        content = str(message.get("content") or "")

    raw_usage = data.get("usage") or {}
    usage = LLMUsage(
        prompt_tokens=int(raw_usage.get("prompt_tokens") or 0),
        completion_tokens=int(raw_usage.get("completion_tokens") or 0),
        total_tokens=int(raw_usage.get("total_tokens") or 0),
    )
    latency_ms = round((time.perf_counter() - start) * 1000, 2)
    return LLMResponse(
        content=content,
        provider=provider,
        model=model,
        usage=usage,
        latency_ms=latency_ms,
    )


async def stream_openai_compatible_chat(
    *,
    provider: AIProvider,
    endpoint_url: str,
    api_key: str,
    messages: Sequence[AIMessage],
    model: str,
    temperature: float,
    max_tokens: int | None,
    timeout_seconds: float,
    transport: httpx.AsyncBaseTransport | None = None,
) -> AsyncIterator[StreamChunk]:
    """Stream SSE chunks from an OpenAI-compatible chat completions endpoint."""
    payload: dict[str, Any] = {
        "model": model,
        "messages": _format_openai_messages(messages),
        "temperature": temperature,
        "stream": True,
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        async with (
            httpx.AsyncClient(timeout=timeout_seconds, transport=transport) as client,
            client.stream("POST", endpoint_url, headers=headers, json=payload) as response,
        ):
            raise_for_provider_status(response, provider)
            async for line in response.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                raw_data = line[5:].strip()
                if raw_data == "[DONE]":
                    yield StreamChunk(delta="", provider=provider, model=model, done=True)
                    return
                chunk_json: dict[str, Any] = json.loads(raw_data)
                choices = chunk_json.get("choices") or []
                if choices and isinstance(choices[0], dict):
                    delta = choices[0].get("delta") or {}
                    text_delta = str(delta.get("content") or "")
                    if text_delta:
                        yield StreamChunk(
                            delta=text_delta,
                            provider=provider,
                            model=model,
                            done=False,
                        )
    except httpx.HTTPError as exc:
        raise ProviderExecutionError(
            f"AI provider '{provider}' streaming failed: {type(exc).__name__}."
        ) from exc
