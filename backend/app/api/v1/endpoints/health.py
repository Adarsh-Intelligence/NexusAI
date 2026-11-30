"""Health and readiness endpoints."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import Engine

from app.api.v1.dependencies import get_app_settings, get_db_engine
from app.core.config import Settings
from app.db.engine import verify_database_connection

router = APIRouter()


class HealthResponse(BaseModel):
    """Liveness response schema."""

    status: Literal["healthy"]
    app: str


class ReadinessResponse(BaseModel):
    """Readiness response schema."""

    status: Literal["ready", "not_ready"]
    database: Literal["connected", "unavailable"]


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Application health check",
)
def health_check(settings: Annotated[Settings, Depends(get_app_settings)]) -> HealthResponse:
    """Verify that the application process is running."""
    return HealthResponse(status="healthy", app=settings.APP_NAME)


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={
        status.HTTP_200_OK: {"model": ReadinessResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse},
    },
    summary="Application readiness check",
)
def readiness_check(engine: Annotated[Engine, Depends(get_db_engine)]) -> JSONResponse:
    """Verify that the application and its database dependency are ready."""
    if verify_database_connection(engine):
        payload = ReadinessResponse(status="ready", database="connected").model_dump()
        return JSONResponse(status_code=status.HTTP_200_OK, content=payload)

    payload = ReadinessResponse(status="not_ready", database="unavailable").model_dump()
    return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=payload)
