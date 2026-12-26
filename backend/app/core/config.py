"""Centralized application configuration using Pydantic Settings."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

AppEnv = Literal["development", "staging", "production", "test"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
AIProvider = Literal["gemini", "openai", "groq", "huggingface"]
TaskName = Literal[
    "query_classification",
    "query_rewriting",
    "planner",
    "research",
    "analysis",
    "rag_generation",
    "summarization",
    "verification",
    "report_generation",
    "memory_extraction",
    "graph_extraction",
    "code_analysis",
]


class TaskModelConfig(BaseModel):
    """Resolved provider and model assignment for a configured task."""

    task: TaskName
    provider: AIProvider
    model: str


_TASK_TO_SETTINGS_ATTRS: dict[TaskName, tuple[str, str]] = {
    "query_classification": ("QUERY_CLASSIFICATION_PROVIDER", "QUERY_CLASSIFICATION_MODEL"),
    "query_rewriting": ("QUERY_REWRITING_PROVIDER", "QUERY_REWRITING_MODEL"),
    "planner": ("PLANNER_PROVIDER", "PLANNER_MODEL"),
    "research": ("RESEARCH_PROVIDER", "RESEARCH_MODEL"),
    "analysis": ("ANALYSIS_PROVIDER", "ANALYSIS_MODEL"),
    "rag_generation": ("RAG_GENERATION_PROVIDER", "RAG_GENERATION_MODEL"),
    "summarization": ("SUMMARIZATION_PROVIDER", "SUMMARIZATION_MODEL"),
    "verification": ("VERIFICATION_PROVIDER", "VERIFICATION_MODEL"),
    "report_generation": ("REPORT_GENERATION_PROVIDER", "REPORT_GENERATION_MODEL"),
    "memory_extraction": ("MEMORY_EXTRACTION_PROVIDER", "MEMORY_EXTRACTION_MODEL"),
    "graph_extraction": ("GRAPH_EXTRACTION_PROVIDER", "GRAPH_EXTRACTION_MODEL"),
    "code_analysis": ("CODE_ANALYSIS_PROVIDER", "CODE_ANALYSIS_MODEL"),
}

_PROVIDER_DEFAULT_MODEL_ATTRS: dict[AIProvider, dict[TaskName, str]] = {
    "gemini": {
        "query_classification": "GEMINI_FAST_MODEL",
        "query_rewriting": "GEMINI_FAST_MODEL",
        "planner": "GEMINI_REASONING_MODEL",
        "research": "GEMINI_RESEARCH_MODEL",
        "analysis": "GEMINI_REASONING_MODEL",
        "rag_generation": "GEMINI_FAST_MODEL",
        "summarization": "GEMINI_SUMMARY_MODEL",
        "verification": "GEMINI_REASONING_MODEL",
        "report_generation": "GEMINI_RESEARCH_MODEL",
        "memory_extraction": "GEMINI_FAST_MODEL",
        "graph_extraction": "GEMINI_FAST_MODEL",
        "code_analysis": "GEMINI_REASONING_MODEL",
    },
    "openai": {
        "query_classification": "OPENAI_FAST_MODEL",
        "query_rewriting": "OPENAI_FAST_MODEL",
        "planner": "OPENAI_REASONING_MODEL",
        "research": "OPENAI_ANALYSIS_MODEL",
        "analysis": "OPENAI_ANALYSIS_MODEL",
        "rag_generation": "OPENAI_RAG_MODEL",
        "summarization": "OPENAI_FAST_MODEL",
        "verification": "OPENAI_VERIFICATION_MODEL",
        "report_generation": "OPENAI_REPORT_MODEL",
        "memory_extraction": "OPENAI_FAST_MODEL",
        "graph_extraction": "OPENAI_ANALYSIS_MODEL",
        "code_analysis": "OPENAI_REASONING_MODEL",
    },
    "groq": {
        "query_classification": "GROQ_CLASSIFICATION_MODEL",
        "query_rewriting": "GROQ_FAST_MODEL",
        "planner": "GROQ_FAST_MODEL",
        "research": "GROQ_FAST_MODEL",
        "analysis": "GROQ_FAST_MODEL",
        "rag_generation": "GROQ_FAST_MODEL",
        "summarization": "GROQ_FAST_MODEL",
        "verification": "GROQ_FAST_MODEL",
        "report_generation": "GROQ_FAST_MODEL",
        "memory_extraction": "GROQ_FAST_MODEL",
        "graph_extraction": "GROQ_FAST_MODEL",
        "code_analysis": "GROQ_FAST_MODEL",
    },
    "huggingface": {
        "query_classification": "HF_CLASSIFICATION_MODEL",
        "query_rewriting": "HF_EMBEDDING_MODEL",
        "planner": "HF_EMBEDDING_MODEL",
        "research": "HF_EMBEDDING_MODEL",
        "analysis": "HF_EMBEDDING_MODEL",
        "rag_generation": "HF_EMBEDDING_MODEL",
        "summarization": "HF_EMBEDDING_MODEL",
        "verification": "HF_RERANKER_MODEL",
        "report_generation": "HF_EMBEDDING_MODEL",
        "memory_extraction": "HF_EMBEDDING_MODEL",
        "graph_extraction": "HF_EMBEDDING_MODEL",
        "code_analysis": "HF_EMBEDDING_MODEL",
    },
}


class Settings(BaseSettings):
    """Application settings loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Application
    APP_NAME: str = Field(default="NexusAI", min_length=1)
    APP_ENV: AppEnv = Field(default="development")
    APP_VERSION: str = Field(default="0.1.0", min_length=1)
    DEBUG: bool = Field(default=False)
    API_V1_PREFIX: str = Field(default="/api/v1")
    LOG_LEVEL: LogLevel = Field(default="INFO")
    ENABLE_DOCS: bool | None = Field(default=None)

    # Database
    DATABASE_URL: str = Field(..., min_length=1)
    DB_POOL_SIZE: int = Field(default=5, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=10, ge=0, le=100)
    DB_POOL_PRE_PING: bool = Field(default=True)
    DB_ECHO: bool = Field(default=False)

    # Security & CORS
    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:5173"]
    )
    CORS_ALLOW_CREDENTIALS: bool = Field(default=True)
    CORS_ALLOW_METHODS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    )
    CORS_ALLOW_HEADERS: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["*"])

    # Authentication & JWT
    JWT_SECRET_KEY: SecretStr = Field(
        default=SecretStr("dev-only-insecure-secret-change-in-production-32bytes")
    )
    JWT_ALGORITHM: str = Field(default="HS256", min_length=1)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=15, ge=1, le=1440)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, ge=1, le=90)
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = Field(default=30, ge=1, le=1440)
    AUTH_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=10, ge=1, le=1000)
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1, le=3600)
    CHAT_RATE_LIMIT_MAX_MESSAGES: int = Field(default=20, ge=1, le=1000)
    CHAT_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1, le=3600)
    AUTH_MAX_FAILED_LOGINS: int = Field(default=5, ge=1, le=100)
    AUTH_LOCKOUT_MINUTES: int = Field(default=15, ge=1, le=1440)

    # AI Provider: Google Gemini
    GEMINI_API_KEY: SecretStr | None = Field(default=None)
    GEMINI_FAST_MODEL: str = Field(default="gemini-flash-latest", min_length=1)
    GEMINI_REASONING_MODEL: str = Field(default="gemini-pro-latest", min_length=1)
    GEMINI_RESEARCH_MODEL: str = Field(default="gemini-pro-latest", min_length=1)
    GEMINI_SUMMARY_MODEL: str = Field(default="gemini-flash-latest", min_length=1)

    # AI Provider: OpenAI
    OPENAI_API_KEY: SecretStr | None = Field(default=None)
    OPENAI_FAST_MODEL: str = Field(default="gpt-4o-mini", min_length=1)
    OPENAI_REASONING_MODEL: str = Field(default="o3-mini", min_length=1)
    OPENAI_ANALYSIS_MODEL: str = Field(default="gpt-4o", min_length=1)
    OPENAI_RAG_MODEL: str = Field(default="gpt-4o", min_length=1)
    OPENAI_VERIFICATION_MODEL: str = Field(default="gpt-4o-mini", min_length=1)
    OPENAI_REPORT_MODEL: str = Field(default="gpt-4o", min_length=1)

    # AI Provider: Groq
    GROQ_API_KEY: SecretStr | None = Field(default=None)
    GROQ_FAST_MODEL: str = Field(default="openai/gpt-oss-20b", min_length=1)
    GROQ_CLASSIFICATION_MODEL: str = Field(default="openai/gpt-oss-20b", min_length=1)

    # AI Provider: Hugging Face
    HF_TOKEN: SecretStr | None = Field(default=None)
    HF_EMBEDDING_MODEL: str = Field(
        default="intfloat/multilingual-e5-base",
        min_length=1,
    )
    HF_RERANKER_MODEL: str = Field(default="BAAI/bge-reranker-large", min_length=1)
    HF_CLASSIFICATION_MODEL: str | None = Field(default=None)

    # Task Routing: Provider Assignments
    QUERY_CLASSIFICATION_PROVIDER: AIProvider = Field(default="groq")
    QUERY_REWRITING_PROVIDER: AIProvider = Field(default="groq")
    PLANNER_PROVIDER: AIProvider = Field(default="gemini")
    RESEARCH_PROVIDER: AIProvider = Field(default="gemini")
    ANALYSIS_PROVIDER: AIProvider = Field(default="openai")
    RAG_GENERATION_PROVIDER: AIProvider = Field(default="openai")
    SUMMARIZATION_PROVIDER: AIProvider = Field(default="gemini")
    VERIFICATION_PROVIDER: AIProvider = Field(default="openai")
    REPORT_GENERATION_PROVIDER: AIProvider = Field(default="openai")
    MEMORY_EXTRACTION_PROVIDER: AIProvider = Field(default="gemini")
    GRAPH_EXTRACTION_PROVIDER: AIProvider = Field(default="openai")
    CODE_ANALYSIS_PROVIDER: AIProvider = Field(default="gemini")

    # Task Routing: Optional Per-Task Model Overrides
    QUERY_CLASSIFICATION_MODEL: str | None = Field(default=None)
    QUERY_REWRITING_MODEL: str | None = Field(default=None)
    PLANNER_MODEL: str | None = Field(default=None)
    RESEARCH_MODEL: str | None = Field(default=None)
    ANALYSIS_MODEL: str | None = Field(default=None)
    RAG_GENERATION_MODEL: str | None = Field(default=None)
    SUMMARIZATION_MODEL: str | None = Field(default=None)
    VERIFICATION_MODEL: str | None = Field(default=None)
    REPORT_GENERATION_MODEL: str | None = Field(default=None)
    MEMORY_EXTRACTION_MODEL: str | None = Field(default=None)
    GRAPH_EXTRACTION_MODEL: str | None = Field(default=None)
    CODE_ANALYSIS_MODEL: str | None = Field(default=None)

    # AI Provider Runtime Policies
    AI_REQUEST_TIMEOUT_SECONDS: float = Field(default=30.0, gt=0.0, le=300.0)
    AI_MAX_RETRIES: int = Field(default=2, ge=0, le=10)
    AI_RETRY_BACKOFF_SECONDS: float = Field(default=0.5, ge=0.0, le=30.0)

    # Infrastructure Placeholders (for future phases)
    REDIS_URL: str | None = Field(default=None)
    QDRANT_URL: str | None = Field(default=None)
    QDRANT_API_KEY: SecretStr | None = Field(default=None)
    NEO4J_URI: str | None = Field(default=None)
    NEO4J_USERNAME: str | None = Field(default=None)
    NEO4J_PASSWORD: SecretStr | None = Field(default=None)
    S3_ENDPOINT_URL: str | None = Field(default=None)
    S3_ACCESS_KEY: SecretStr | None = Field(default=None)
    S3_SECRET_KEY: SecretStr | None = Field(default=None)
    S3_BUCKET_NAME: str | None = Field(default=None)

    @field_validator("API_V1_PREFIX")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        """Ensure API prefix starts with `/` and has no trailing slash."""
        cleaned = value.strip()
        if not cleaned.startswith("/"):
            raise ValueError("API_V1_PREFIX must start with '/'")
        if len(cleaned) > 1 and cleaned.endswith("/"):
            cleaned = cleaned.rstrip("/")
        return cleaned

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        """Validate and normalize DATABASE_URL for SQLAlchemy + psycopg3."""
        cleaned = value.strip()
        if "://" not in cleaned:
            raise ValueError("DATABASE_URL must be a valid SQLAlchemy connection URI")
        if cleaned.startswith("postgres://"):
            cleaned = "postgresql+psycopg://" + cleaned[len("postgres://") :]
        elif cleaned.startswith("postgresql://"):
            cleaned = "postgresql+psycopg://" + cleaned[len("postgresql://") :]
        return cleaned

    @field_validator("LOG_LEVEL", mode="before")
    @classmethod
    def normalize_log_level(cls, value: Any) -> Any:
        """Normalize log level strings to uppercase."""
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator(
        "QUERY_CLASSIFICATION_PROVIDER",
        "QUERY_REWRITING_PROVIDER",
        "PLANNER_PROVIDER",
        "RESEARCH_PROVIDER",
        "ANALYSIS_PROVIDER",
        "RAG_GENERATION_PROVIDER",
        "SUMMARIZATION_PROVIDER",
        "VERIFICATION_PROVIDER",
        "REPORT_GENERATION_PROVIDER",
        "MEMORY_EXTRACTION_PROVIDER",
        "GRAPH_EXTRACTION_PROVIDER",
        "CODE_ANALYSIS_PROVIDER",
        mode="before",
    )
    @classmethod
    def normalize_provider_name(cls, value: Any) -> Any:
        """Normalize AI provider names to lowercase."""
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator(
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "GROQ_API_KEY",
        "HF_TOKEN",
        "HF_CLASSIFICATION_MODEL",
        "QUERY_CLASSIFICATION_MODEL",
        "QUERY_REWRITING_MODEL",
        "PLANNER_MODEL",
        "RESEARCH_MODEL",
        "ANALYSIS_MODEL",
        "RAG_GENERATION_MODEL",
        "SUMMARIZATION_MODEL",
        "VERIFICATION_MODEL",
        "REPORT_GENERATION_MODEL",
        "MEMORY_EXTRACTION_MODEL",
        "GRAPH_EXTRACTION_MODEL",
        "CODE_ANALYSIS_MODEL",
        "REDIS_URL",
        "QDRANT_URL",
        "QDRANT_API_KEY",
        "NEO4J_URI",
        "NEO4J_USERNAME",
        "NEO4J_PASSWORD",
        "S3_ENDPOINT_URL",
        "S3_ACCESS_KEY",
        "S3_SECRET_KEY",
        "S3_BUCKET_NAME",
        mode="before",
    )
    @classmethod
    def empty_string_to_none(cls, value: Any) -> Any:
        """Convert blank environment variable values to None."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("CORS_ORIGINS", "CORS_ALLOW_METHODS", "CORS_ALLOW_HEADERS", mode="before")
    @classmethod
    def parse_str_list(cls, value: Any) -> Any:
        """Support JSON arrays or comma-separated strings for list settings."""
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def validate_security_invariants(self) -> Settings:
        """Enforce environment-specific security and model invariants."""
        jwt_secret = self.JWT_SECRET_KEY.get_secret_value()
        if len(jwt_secret) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters long")
        if self.APP_ENV == "production":
            if self.DEBUG:
                raise ValueError("DEBUG must be False in production")
            if jwt_secret == "dev-only-insecure-secret-change-in-production-32bytes":
                raise ValueError("JWT_SECRET_KEY must be explicitly configured in production")
            if self.CORS_ALLOW_CREDENTIALS and "*" in self.CORS_ORIGINS:
                raise ValueError(
                    "Wildcard '*' in CORS_ORIGINS is not allowed in production "
                    "when CORS_ALLOW_CREDENTIALS is enabled"
                )
        return self

    @property
    def docs_enabled(self) -> bool:
        """Return whether OpenAPI documentation routes should be exposed."""
        if self.ENABLE_DOCS is not None:
            return self.ENABLE_DOCS
        return self.APP_ENV != "production"

    def is_provider_configured(self, provider: AIProvider) -> bool:
        """Return True when the API key/token for the given provider is set."""
        key_map: dict[AIProvider, SecretStr | None] = {
            "gemini": self.GEMINI_API_KEY,
            "openai": self.OPENAI_API_KEY,
            "groq": self.GROQ_API_KEY,
            "huggingface": self.HF_TOKEN,
        }
        secret = key_map[provider]
        return secret is not None and bool(secret.get_secret_value().strip())

    def get_task_model_config(self, task: TaskName) -> TaskModelConfig:
        """Resolve the configured provider and model name for a specific task."""
        provider_attr, model_override_attr = _TASK_TO_SETTINGS_ATTRS[task]
        provider: AIProvider = getattr(self, provider_attr)
        override_model: str | None = getattr(self, model_override_attr)
        if override_model:
            return TaskModelConfig(task=task, provider=provider, model=override_model)

        default_attr = _PROVIDER_DEFAULT_MODEL_ATTRS[provider][task]
        resolved_model: str | None = getattr(self, default_attr)
        if not resolved_model:
            # Fallback for optional provider models (e.g., HF_CLASSIFICATION_MODEL).
            resolved_model = self.HF_EMBEDDING_MODEL
        return TaskModelConfig(task=task, provider=provider, model=resolved_model)


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
