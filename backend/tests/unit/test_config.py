"""Unit tests for centralized configuration management."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings, TaskName


def test_settings_loads_valid_values() -> None:
    """Valid settings initialize with expected defaults and normalized values."""
    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/nexusai",
        LOG_LEVEL="debug",
        API_V1_PREFIX="/api/v1/",
        CORS_ORIGINS="http://localhost:3000, http://localhost:5173",
    )

    assert settings.APP_NAME == "NexusAI"
    assert settings.LOG_LEVEL == "DEBUG"
    assert settings.API_V1_PREFIX == "/api/v1"
    assert settings.CORS_ORIGINS == ["http://localhost:3000", "http://localhost:5173"]
    assert settings.docs_enabled is True


def test_settings_requires_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing DATABASE_URL fails clearly with ValidationError."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_rejects_invalid_database_url() -> None:
    """Invalid DATABASE_URL without scheme fails validation."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, DATABASE_URL="not-a-valid-url")


def test_settings_normalizes_render_postgres_urls() -> None:
    """Render-style postgres:// and postgresql:// URLs normalize to postgresql+psycopg://."""
    s1 = Settings(_env_file=None, DATABASE_URL="postgres://user:pass@host:5432/db")
    s2 = Settings(_env_file=None, DATABASE_URL="postgresql://user:pass@host:5432/db")
    assert s1.DATABASE_URL == "postgresql+psycopg://user:pass@host:5432/db"
    assert s2.DATABASE_URL == "postgresql+psycopg://user:pass@host:5432/db"


def test_cors_origins_env_accepts_plain_and_comma_separated_strings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CORS_ORIGINS env var accepts plain URLs without failing JSON pre-decoding."""
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("CORS_ORIGINS", "https://nexusai-frontend-teal.vercel.app")
    settings = Settings(_env_file=None)
    assert settings.CORS_ORIGINS == ["https://nexusai-frontend-teal.vercel.app"]


def test_settings_rejects_invalid_app_env() -> None:
    """Invalid APP_ENV value fails validation."""
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            APP_ENV="invalid-env",
            DATABASE_URL="sqlite+pysqlite:///:memory:",
        )


def test_settings_rejects_invalid_api_prefix() -> None:
    """API_V1_PREFIX must begin with a forward slash."""
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DATABASE_URL="sqlite+pysqlite:///:memory:",
            API_V1_PREFIX="api/v1",
        )


def test_production_disallows_debug_mode() -> None:
    """Production environment must not allow DEBUG=True."""
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=True,
            DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/nexusai",
            CORS_ORIGINS=["https://app.nexusai.example"],
        )


def test_production_disallows_wildcard_cors_with_credentials() -> None:
    """Production environment must reject '*' CORS origin when credentials are enabled."""
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=False,
            DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/nexusai",
            CORS_ORIGINS=["*"],
            CORS_ALLOW_CREDENTIALS=True,
        )


def test_production_disables_docs_by_default() -> None:
    """OpenAPI docs are disabled by default in production."""
    settings = Settings(
        _env_file=None,
        APP_ENV="production",
        DEBUG=False,
        DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/nexusai",
        CORS_ORIGINS=["https://app.nexusai.example"],
        JWT_SECRET_KEY="prod-test-only-secret-key-with-32-plus-bytes",
    )
    assert settings.docs_enabled is False


def test_production_requires_explicit_jwt_secret() -> None:
    """Production environment must reject the development-only default JWT secret."""
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=False,
            DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/nexusai",
            CORS_ORIGINS=["https://app.nexusai.example"],
        )


def test_four_ai_provider_defaults_and_optional_keys() -> None:
    """All four AI providers have model defaults and do not require API keys at startup."""
    settings = Settings(
        _env_file=None,
        DATABASE_URL="sqlite+pysqlite:///:memory:",
        GEMINI_API_KEY="",
        OPENAI_API_KEY="   ",
        GROQ_API_KEY=None,
        HF_TOKEN="",
    )

    assert settings.GEMINI_API_KEY is None
    assert settings.OPENAI_API_KEY is None
    assert settings.GROQ_API_KEY is None
    assert settings.HF_TOKEN is None

    assert settings.is_provider_configured("gemini") is False
    assert settings.is_provider_configured("openai") is False
    assert settings.is_provider_configured("groq") is False
    assert settings.is_provider_configured("huggingface") is False

    assert settings.GEMINI_FAST_MODEL
    assert settings.GEMINI_REASONING_MODEL
    assert settings.GEMINI_RESEARCH_MODEL
    assert settings.GEMINI_SUMMARY_MODEL
    assert settings.OPENAI_FAST_MODEL
    assert settings.OPENAI_REASONING_MODEL
    assert settings.OPENAI_ANALYSIS_MODEL
    assert settings.OPENAI_RAG_MODEL
    assert settings.OPENAI_VERIFICATION_MODEL
    assert settings.OPENAI_REPORT_MODEL
    assert settings.GROQ_FAST_MODEL
    assert settings.GROQ_CLASSIFICATION_MODEL
    assert settings.HF_EMBEDDING_MODEL
    assert settings.HF_RERANKER_MODEL
    assert settings.HF_CLASSIFICATION_MODEL is None


def test_provider_secrets_are_masked_in_repr_and_str() -> None:
    """SecretStr fields mask API keys and infrastructure passwords in string output."""
    settings = Settings(
        _env_file=None,
        DATABASE_URL="sqlite+pysqlite:///:memory:",
        GEMINI_API_KEY="test-gemini-placeholder",
        OPENAI_API_KEY="test-openai-placeholder",
        GROQ_API_KEY="test-groq-placeholder",
        HF_TOKEN="test-hf-placeholder",
        QDRANT_API_KEY="test-qdrant-placeholder",
        NEO4J_PASSWORD="test-neo4j-placeholder",
        S3_ACCESS_KEY="test-s3-access-placeholder",
        S3_SECRET_KEY="test-s3-secret-placeholder",
    )

    rendered = f"{settings!r} {settings!s}"
    for secret_value in (
        "test-gemini-placeholder",
        "test-openai-placeholder",
        "test-groq-placeholder",
        "test-hf-placeholder",
        "test-qdrant-placeholder",
        "test-neo4j-placeholder",
        "test-s3-access-placeholder",
        "test-s3-secret-placeholder",
    ):
        assert secret_value not in rendered

    assert settings.is_provider_configured("gemini") is True
    assert settings.is_provider_configured("openai") is True
    assert settings.is_provider_configured("groq") is True
    assert settings.is_provider_configured("huggingface") is True


def test_task_routing_resolution_and_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    """Task routing resolves all 12 tasks and supports provider/model switching via env vars."""
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("PLANNER_PROVIDER", "OpenAI")
    monkeypatch.setenv("RESEARCH_PROVIDER", "gemini")
    monkeypatch.setenv("RESEARCH_MODEL", "custom-research-model")

    settings = Settings(_env_file=None)

    all_tasks: tuple[TaskName, ...] = (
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
    )
    for task in all_tasks:
        resolved = settings.get_task_model_config(task)
        assert resolved.task == task
        assert resolved.provider in ("gemini", "openai", "groq", "huggingface")
        assert len(resolved.model) > 0

    planner_cfg = settings.get_task_model_config("planner")
    assert planner_cfg.provider == "openai"
    assert planner_cfg.model == settings.OPENAI_REASONING_MODEL

    research_cfg = settings.get_task_model_config("research")
    assert research_cfg.provider == "gemini"
    assert research_cfg.model == "custom-research-model"


def test_task_routing_rejects_unknown_provider() -> None:
    """Unknown AI provider names fail validation clearly."""
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DATABASE_URL="sqlite+pysqlite:///:memory:",
            PLANNER_PROVIDER="unknown-provider",
        )


def test_infrastructure_placeholders_default_to_none() -> None:
    """Future infrastructure settings are optional and default to None."""
    settings = Settings(
        _env_file=None,
        DATABASE_URL="sqlite+pysqlite:///:memory:",
    )

    assert settings.REDIS_URL is None
    assert settings.QDRANT_URL is None
    assert settings.QDRANT_API_KEY is None
    assert settings.NEO4J_URI is None
    assert settings.NEO4J_USERNAME is None
    assert settings.NEO4J_PASSWORD is None
    assert settings.S3_ENDPOINT_URL is None
    assert settings.S3_ACCESS_KEY is None
    assert settings.S3_SECRET_KEY is None
    assert settings.S3_BUCKET_NAME is None
