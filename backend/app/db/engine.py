"""SQLAlchemy engine initialization and connectivity verification."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.core.security import redact_database_url

logger = logging.getLogger(__name__)


def create_db_engine(settings: Settings) -> Engine:
    """Create and configure a synchronous SQLAlchemy Engine."""
    url = settings.DATABASE_URL
    engine_kwargs: dict[str, Any] = {
        "echo": settings.DB_ECHO,
        "pool_pre_ping": settings.DB_POOL_PRE_PING,
    }

    if url.startswith("sqlite"):
        engine_kwargs["connect_args"] = {"check_same_thread": False}
    else:
        engine_kwargs["pool_size"] = settings.DB_POOL_SIZE
        engine_kwargs["max_overflow"] = settings.DB_MAX_OVERFLOW

    logger.info(
        "Initializing database engine",
        extra={"database_url": redact_database_url(url)},
    )
    return create_engine(url, **engine_kwargs)


def verify_database_connection(engine: Engine) -> bool:
    """Execute a lightweight query to verify database connectivity."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError as exc:
        logger.warning(
            "Database connectivity check failed",
            extra={"error_type": type(exc).__name__},
        )
        return False
