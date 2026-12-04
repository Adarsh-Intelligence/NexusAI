"""AI Provider Layer: unified LLM/embedding interfaces and task-based router."""

from app.ai.base import (
    AIMessage,
    EmbeddingResponse,
    LLMProvider,
    LLMResponse,
    LLMUsage,
    StreamChunk,
)
from app.ai.providers import (
    GeminiProvider,
    GroqProvider,
    HuggingFaceProvider,
    MockProvider,
    OpenAIProvider,
)
from app.ai.router import TaskRouter

__all__ = [
    "AIMessage",
    "EmbeddingResponse",
    "GeminiProvider",
    "GroqProvider",
    "HuggingFaceProvider",
    "LLMProvider",
    "LLMResponse",
    "LLMUsage",
    "MockProvider",
    "OpenAIProvider",
    "StreamChunk",
    "TaskRouter",
]
