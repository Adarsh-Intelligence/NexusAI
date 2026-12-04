"""AI provider status and routing inspection endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel

from app.ai.router import TaskRouter
from app.api.v1.dependencies import get_app_settings, get_current_user
from app.core.config import AIProvider, Settings, TaskModelConfig, TaskName
from app.models.user import User

router = APIRouter(prefix="/providers", tags=["providers"])

_ALL_TASKS: tuple[TaskName, ...] = (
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


class ProvidersStatusResponse(BaseModel):
    """Safe provider configuration status without exposing any API keys."""

    providers: dict[AIProvider, bool]
    task_routing: list[TaskModelConfig]


@router.get(
    "/status",
    response_model=ProvidersStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Inspect configured AI providers and task routing",
)
def get_providers_status(
    _current_user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ProvidersStatusResponse:
    """Return configured state of each AI provider and active task-routing assignments."""
    task_router = TaskRouter(settings)
    return ProvidersStatusResponse(
        providers=task_router.get_provider_status(),
        task_routing=[settings.get_task_model_config(task) for task in _ALL_TASKS],
    )
