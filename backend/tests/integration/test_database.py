"""Integration tests for database infrastructure and Alembic configuration."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import Base
from app.db.engine import create_db_engine, verify_database_connection
from app.db.session import get_db


def test_verify_database_connection_succeeds_for_valid_engine(test_settings: Settings) -> None:
    """verify_database_connection returns True for a reachable database."""
    engine = create_db_engine(test_settings)
    try:
        assert verify_database_connection(engine) is True
    finally:
        engine.dispose()


def test_verify_database_connection_returns_false_for_unreachable_db() -> None:
    """verify_database_connection returns False when database is unreachable."""
    bad_settings = Settings(
        _env_file=None,
        APP_ENV="test",
        DATABASE_URL="postgresql+psycopg://user:pass@127.0.0.1:1/missing?connect_timeout=1",
    )
    engine = create_db_engine(bad_settings)
    try:
        assert verify_database_connection(engine) is False
    finally:
        engine.dispose()


def test_get_db_dependency_lifecycle(app: FastAPI) -> None:
    """get_db yields a working SQLAlchemy Session and closes it after request."""

    @app.get("/api/v1/_test-db")
    def query_db(db: Annotated[Session, Depends(get_db)]) -> dict[str, int]:
        value = db.execute(text("SELECT 1")).scalar_one()
        return {"result": int(value)}

    with TestClient(app) as test_client:
        response = test_client.get("/api/v1/_test-db")
        assert response.status_code == 200
        assert response.json() == {"result": 1}


def test_get_db_rolls_back_on_exception(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    """get_db rolls back the session when an exception occurs during request handling."""
    rolled_back = False

    with TestClient(app, raise_server_exceptions=False) as test_client:
        original_factory = app.state.session_factory

        def tracked_factory() -> Session:
            session: Session = original_factory()
            original_rollback = session.rollback

            def wrapped_rollback() -> None:
                nonlocal rolled_back
                rolled_back = True
                original_rollback()

            monkeypatch.setattr(session, "rollback", wrapped_rollback)
            return session

        app.state.session_factory = tracked_factory

        @app.get("/api/v1/_test-db-fail")
        def fail_db(_db: Annotated[Session, Depends(get_db)]) -> None:
            raise RuntimeError("force rollback")

        response = test_client.get("/api/v1/_test-db-fail")
        assert response.status_code == 500
        assert rolled_back is True


def test_alembic_config_and_metadata_load() -> None:
    """Alembic configuration and SQLAlchemy Base metadata are valid."""
    backend_dir = Path(__file__).resolve().parents[2]
    alembic_ini = backend_dir / "alembic.ini"
    assert alembic_ini.exists()

    alembic_cfg = Config(str(alembic_ini))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    script = ScriptDirectory.from_config(alembic_cfg)
    assert script is not None
    assert Base.metadata is not None
