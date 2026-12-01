"""FastAPI application factory and lifespan management."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.db.engine import create_db_engine
from app.db.session import create_session_factory
from app.middleware.request_context import RequestContextMiddleware

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    app_settings = settings or get_settings()
    configure_logging(app_settings.LOG_LEVEL)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        engine = create_db_engine(app_settings)
        session_factory = create_session_factory(engine)
        application.state.settings = app_settings
        application.state.engine = engine
        application.state.session_factory = session_factory
        logger.info(
            "Application started",
            extra={
                "app": app_settings.APP_NAME,
                "env": app_settings.APP_ENV,
                "version": app_settings.APP_VERSION,
            },
        )
        try:
            yield
        finally:
            engine.dispose()
            logger.info("Application shut down", extra={"app": app_settings.APP_NAME})

    app = FastAPI(
        title=app_settings.APP_NAME,
        version=app_settings.APP_VERSION,
        debug=app_settings.DEBUG,
        docs_url="/docs" if app_settings.docs_enabled else None,
        redoc_url="/redoc" if app_settings.docs_enabled else None,
        openapi_url="/openapi.json" if app_settings.docs_enabled else None,
        lifespan=lifespan,
    )

    app.state.settings = app_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.CORS_ORIGINS,
        allow_credentials=app_settings.CORS_ALLOW_CREDENTIALS,
        allow_methods=app_settings.CORS_ALLOW_METHODS,
        allow_headers=app_settings.CORS_ALLOW_HEADERS,
    )
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)
    app.include_router(api_router, prefix=app_settings.API_V1_PREFIX)

    frontend_index = Path(__file__).resolve().parents[2] / "frontend" / "index.html"
    if frontend_index.exists():

        @app.get("/", include_in_schema=False)
        def serve_frontend() -> FileResponse:
            """Serve the NexusAI frontend landing page."""
            return FileResponse(frontend_index)

    return app


def __getattr__(name: str) -> FastAPI:
    """Lazily construct the default ASGI app when `app.main:app` is imported."""
    if name == "app":
        return create_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
