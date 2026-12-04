"""Deterministic mock AI provider for unit/integration tests and CI."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence

from app.ai.base import (
    AIMessage,
    EmbeddingResponse,
    LLMProvider,
    LLMResponse,
    LLMUsage,
    StreamChunk,
)
from app.core.config import AIProvider
from app.core.exceptions import ProviderExecutionError


class MockProvider(LLMProvider):
    """In-memory mock provider requiring no network access or API keys."""

    def __init__(
        self,
        *,
        provider_name: AIProvider = "gemini",
        configured: bool = True,
        response_text: str = "Mock response",
        fail_times: int = 0,
        embedding_dim: int = 8,
    ) -> None:
        self.provider_name: AIProvider = provider_name
        self._configured = configured
        self._response_text = response_text
        self._remaining_failures = fail_times
        self._embedding_dim = embedding_dim
        self.calls: int = 0

    def is_configured(self) -> bool:
        """Return configured state for testing."""
        return self._configured

    async def generate(
        self,
        messages: Sequence[AIMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        """Return a deterministic mock generation response or simulate failures."""
        del temperature, max_tokens, timeout_seconds
        self.calls += 1
        if self._remaining_failures > 0:
            self._remaining_failures -= 1
            raise ProviderExecutionError(f"Simulated {self.provider_name} failure.")

        prompt_chars = sum(len(m.content) for m in messages)
        prompt_tokens = max(1, prompt_chars // 4)
        completion_tokens = max(1, len(self._response_text) // 4)
        return LLMResponse(
            content=self._response_text,
            provider=self.provider_name,
            model=model,
            usage=LLMUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
            latency_ms=1.5,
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
        """Stream the mock response word by word."""
        del messages, temperature, max_tokens, timeout_seconds
        self.calls += 1
        if self._remaining_failures > 0:
            self._remaining_failures -= 1
            raise ProviderExecutionError(f"Simulated {self.provider_name} stream failure.")

        words = self._response_text.split(" ")
        for idx, word in enumerate(words):
            suffix = " " if idx < len(words) - 1 else ""
            yield StreamChunk(
                delta=f"{word}{suffix}",
                provider=self.provider_name,
                model=model,
                done=False,
            )
        yield StreamChunk(
            delta="",
            provider=self.provider_name,
            model=model,
            done=True,
            usage=LLMUsage(
                prompt_tokens=4, completion_tokens=len(words), total_tokens=4 + len(words)
            ),
        )

    async def embed(
        self,
        texts: Sequence[str],
        *,
        model: str,
        timeout_seconds: float | None = None,
    ) -> EmbeddingResponse:
        """Return deterministic fixed-dimension embeddings."""
        del timeout_seconds
        self.calls += 1
        if self._remaining_failures > 0:
            self._remaining_failures -= 1
            raise ProviderExecutionError(f"Simulated {self.provider_name} embed failure.")

        vectors = [
            [round(((idx + 1) * (dim + 1)) * 0.01, 4) for dim in range(self._embedding_dim)]
            for idx, _ in enumerate(texts)
        ]
        return EmbeddingResponse(
            embeddings=vectors,
            provider=self.provider_name,
            model=model,
            dimensions=self._embedding_dim,
            latency_ms=1.0,
        )
