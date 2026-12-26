"""Common AI provider interfaces and normalized request/response schemas."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Sequence
from typing import Literal

from pydantic import BaseModel, Field

from app.core.config import AIProvider


class AIMessage(BaseModel):
    """Normalized chat message passed to any AI provider."""

    role: Literal["system", "user", "assistant"]
    content: str = Field(..., min_length=1)
    image_data_urls: list[str] = Field(default_factory=list)


class LLMUsage(BaseModel):
    """Normalized token usage metrics."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class LLMResponse(BaseModel):
    """Normalized non-streaming text generation response."""

    content: str
    provider: AIProvider
    model: str
    usage: LLMUsage = Field(default_factory=LLMUsage)
    latency_ms: float = 0.0


class StreamChunk(BaseModel):
    """Normalized streaming delta chunk."""

    delta: str
    provider: AIProvider
    model: str
    done: bool = False
    usage: LLMUsage | None = None


class EmbeddingResponse(BaseModel):
    """Normalized vector embedding response."""

    embeddings: list[list[float]]
    provider: AIProvider
    model: str
    dimensions: int
    latency_ms: float = 0.0


class LLMProvider(ABC):
    """Abstract base interface implemented by all AI provider adapters."""

    provider_name: AIProvider

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if this provider has the credentials required to execute calls."""

    @abstractmethod
    async def generate(
        self,
        messages: Sequence[AIMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        """Generate a complete response for the given message sequence."""

    @abstractmethod
    def stream(
        self,
        messages: Sequence[AIMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> AsyncIterator[StreamChunk]:
        """Yield incremental response chunks for the given message sequence."""

    @abstractmethod
    async def embed(
        self,
        texts: Sequence[str],
        *,
        model: str,
        timeout_seconds: float | None = None,
    ) -> EmbeddingResponse:
        """Generate vector embeddings for one or more input strings."""
