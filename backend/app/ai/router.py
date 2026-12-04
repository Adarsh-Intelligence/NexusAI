"""Task-based AI model router with retries, backoff, fallback, and telemetry."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Sequence

from app.ai.base import (
    AIMessage,
    EmbeddingResponse,
    LLMProvider,
    LLMResponse,
    StreamChunk,
)
from app.ai.providers.gemini import GeminiProvider
from app.ai.providers.groq import GroqProvider
from app.ai.providers.huggingface import HuggingFaceProvider
from app.ai.providers.openai import OpenAIProvider
from app.core.config import AIProvider, Settings, TaskName
from app.core.exceptions import ProviderExecutionError, ProviderNotConfiguredError

logger = logging.getLogger(__name__)

_DEFAULT_FALLBACK_ORDER: tuple[AIProvider, ...] = ("gemini", "openai", "groq", "huggingface")


class TaskRouter:
    """Route AI tasks to configured providers with retries, backoff, and fallback."""

    def __init__(
        self,
        settings: Settings,
        *,
        providers: dict[AIProvider, LLMProvider] | None = None,
    ) -> None:
        self._settings = settings
        self._providers: dict[AIProvider, LLMProvider] = providers or {
            "gemini": GeminiProvider(settings),
            "openai": OpenAIProvider(settings),
            "groq": GroqProvider(settings),
            "huggingface": HuggingFaceProvider(settings),
        }

    def get_provider(self, provider_name: AIProvider) -> LLMProvider:
        """Return the adapter instance for a given provider name."""
        return self._providers[provider_name]

    def get_provider_status(self) -> dict[AIProvider, bool]:
        """Return configured boolean status for all registered AI providers."""
        return {name: provider.is_configured() for name, provider in self._providers.items()}

    def resolve_task(self, task: TaskName) -> tuple[LLMProvider, str]:
        """Return `(provider_adapter, model_name)` configured for the given task."""
        cfg = self._settings.get_task_model_config(task)
        return self._providers[cfg.provider], cfg.model

    def _fallback_candidates(
        self,
        *,
        primary_provider: AIProvider,
        task: TaskName,
    ) -> list[tuple[LLMProvider, str]]:
        candidates: list[tuple[LLMProvider, str]] = []
        for candidate_name in _DEFAULT_FALLBACK_ORDER:
            if candidate_name == primary_provider:
                continue
            provider = self._providers.get(candidate_name)
            if provider is None or not provider.is_configured():
                continue
            fallback_settings = self._settings.model_copy(
                update={
                    f"{task.upper()}_PROVIDER": candidate_name,
                    f"{task.upper()}_MODEL": None,
                }
            )
            fallback_cfg = fallback_settings.get_task_model_config(task)
            candidates.append((provider, fallback_cfg.model))
        return candidates

    async def _run_with_retries(
        self,
        *,
        provider: LLMProvider,
        model: str,
        task: TaskName,
        messages: Sequence[AIMessage],
        temperature: float,
        max_tokens: int | None,
    ) -> LLMResponse:
        if not provider.is_configured():
            raise ProviderNotConfiguredError(provider.provider_name)

        max_attempts = self._settings.AI_MAX_RETRIES + 1
        last_error: ProviderExecutionError | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                response = await provider.generate(
                    messages,
                    model=model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout_seconds=self._settings.AI_REQUEST_TIMEOUT_SECONDS,
                )
                logger.info(
                    "AI generation completed",
                    extra={
                        "task": task,
                        "provider": response.provider,
                        "model": response.model,
                        "prompt_tokens": response.usage.prompt_tokens,
                        "completion_tokens": response.usage.completion_tokens,
                        "total_tokens": response.usage.total_tokens,
                        "latency_ms": response.latency_ms,
                    },
                )
                return response
            except ProviderExecutionError as exc:
                last_error = exc
                logger.warning(
                    "AI provider attempt failed",
                    extra={
                        "task": task,
                        "provider": provider.provider_name,
                        "model": model,
                        "attempt": attempt,
                        "max_attempts": max_attempts,
                        "error_code": exc.code,
                    },
                )
                if attempt < max_attempts and self._settings.AI_RETRY_BACKOFF_SECONDS > 0:
                    delay = self._settings.AI_RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1))
                    await asyncio.sleep(delay)

        assert last_error is not None
        raise last_error

    async def generate_for_task(
        self,
        task: TaskName,
        messages: Sequence[AIMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        allow_fallback: bool = True,
    ) -> LLMResponse:
        """Execute non-streaming generation for a task with retries and optional fallback."""
        primary, primary_model = self.resolve_task(task)
        try:
            return await self._run_with_retries(
                provider=primary,
                model=primary_model,
                task=task,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        except (ProviderExecutionError, ProviderNotConfiguredError) as primary_exc:
            if not allow_fallback:
                raise
            for fallback_provider, fallback_model in self._fallback_candidates(
                primary_provider=primary.provider_name,
                task=task,
            ):
                try:
                    logger.info(
                        "Falling back to alternate AI provider",
                        extra={
                            "task": task,
                            "from_provider": primary.provider_name,
                            "to_provider": fallback_provider.provider_name,
                            "model": fallback_model,
                        },
                    )
                    return await self._run_with_retries(
                        provider=fallback_provider,
                        model=fallback_model,
                        task=task,
                        messages=messages,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )
                except (ProviderExecutionError, ProviderNotConfiguredError):
                    continue
            raise primary_exc

    async def stream_for_task(
        self,
        task: TaskName,
        messages: Sequence[AIMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamChunk]:
        """Stream response chunks for the configured task provider."""
        provider, model = self.resolve_task(task)
        if not provider.is_configured():
            raise ProviderNotConfiguredError(provider.provider_name)

        async for chunk in provider.stream(
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=self._settings.AI_REQUEST_TIMEOUT_SECONDS,
        ):
            yield chunk

    async def embed(
        self,
        texts: Sequence[str],
        *,
        provider_name: AIProvider = "huggingface",
        model: str | None = None,
    ) -> EmbeddingResponse:
        """Generate embeddings using the specified provider (defaults to Hugging Face)."""
        provider = self._providers[provider_name]
        if not provider.is_configured():
            raise ProviderNotConfiguredError(provider.provider_name)

        resolved_model = model or self._settings.HF_EMBEDDING_MODEL
        response = await provider.embed(
            texts,
            model=resolved_model,
            timeout_seconds=self._settings.AI_REQUEST_TIMEOUT_SECONDS,
        )
        logger.info(
            "AI embeddings generated",
            extra={
                "provider": response.provider,
                "model": response.model,
                "count": len(response.embeddings),
                "dimensions": response.dimensions,
                "latency_ms": response.latency_ms,
            },
        )
        return response
