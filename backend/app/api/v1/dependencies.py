"""Shared API v1 dependencies."""

from __future__ import annotations

from fastapi import Request
from sqlalchemy import Engine

from app.core.config import Settings
from app.db.session import get_db

__all__ = ["get_app_settings", "get_db", "get_db_engine"]


def get_app_settings(request: Request) -> Settings:
    """Return the active application Settings instance."""
    settings: Settings = request.app.state.settings
    return settings


def get_db_engine(request: Request) -> Engine:
    """Return the active SQLAlchemy Engine instance."""
    engine: Engine = request.app.state.engine
    return engine
