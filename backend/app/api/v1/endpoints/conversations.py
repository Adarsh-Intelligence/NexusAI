"""Conversation and chat endpoints with SSE streaming support."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.ai.router import TaskRouter
from app.api.v1.dependencies import get_app_settings, get_current_user, get_db, rate_limit_chat
from app.core.config import Settings
from app.models.user import User
from app.schemas.auth import MessageResponse as StatusMessageResponse
from app.schemas.conversation import (
    ChatTurnResponse,
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationResponse,
    ConversationUpdateRequest,
    MessageResponse,
    SendMessageRequest,
)
from app.services.chat_service import ChatService

router = APIRouter(prefix="/conversations", tags=["conversations"])


def get_task_router(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> TaskRouter:
    """Return an injected TaskRouter from app.state or construct one from settings."""
    custom_router: TaskRouter | None = getattr(request.app.state, "task_router", None)
    if custom_router is not None:
        return custom_router
    return TaskRouter(settings)


@router.post(
    "",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new conversation",
)
def create_conversation(
    payload: ConversationCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    task_router: Annotated[TaskRouter, Depends(get_task_router)],
) -> ConversationResponse:
    """Create a new conversation owned by the current user."""
    conv = ChatService(db, task_router).create_conversation(
        user_id=current_user.id,
        title=payload.title,
    )
    return ConversationResponse.model_validate(conv)


@router.get(
    "",
    response_model=ConversationListResponse,
    status_code=status.HTTP_200_OK,
    summary="List user conversations",
)
def list_conversations(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    task_router: Annotated[TaskRouter, Depends(get_task_router)],
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConversationListResponse:
    """List paginated conversations owned by the current user."""
    items, total = ChatService(db, task_router).list_conversations(
        user_id=current_user.id,
        query=q,
        limit=limit,
        offset=offset,
    )
    return ConversationListResponse(
        items=[ConversationResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.patch(
    "/{conversation_id}",
    response_model=ConversationResponse,
    status_code=status.HTTP_200_OK,
    summary="Rename a conversation",
)
def rename_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    task_router: Annotated[TaskRouter, Depends(get_task_router)],
) -> ConversationResponse:
    """Rename a conversation owned by the current user."""
    conv = ChatService(db, task_router).rename_conversation(
        conversation_id,
        user_id=current_user.id,
        title=payload.title,
    )
    return ConversationResponse.model_validate(conv)


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get conversation and message history",
)
def get_conversation(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    task_router: Annotated[TaskRouter, Depends(get_task_router)],
) -> ConversationDetailResponse:
    """Fetch a conversation owned by the current user including its messages."""
    conv = ChatService(db, task_router).get_conversation(
        conversation_id,
        user_id=current_user.id,
    )
    return ConversationDetailResponse(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[MessageResponse.model_validate(m) for m in conv.messages],
    )


@router.delete(
    "/{conversation_id}",
    response_model=StatusMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete a conversation",
)
def delete_conversation(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    task_router: Annotated[TaskRouter, Depends(get_task_router)],
) -> StatusMessageResponse:
    """Delete a conversation owned by the current user."""
    ChatService(db, task_router).delete_conversation(
        conversation_id,
        user_id=current_user.id,
    )
    return StatusMessageResponse(message="Conversation deleted successfully.")


@router.post(
    "/{conversation_id}/messages",
    response_model=ChatTurnResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limit_chat)],
    summary="Send a message and receive AI response (JSON or SSE stream)",
)
async def send_message(
    conversation_id: uuid.UUID,
    payload: SendMessageRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    task_router: Annotated[TaskRouter, Depends(get_task_router)],
) -> ChatTurnResponse | StreamingResponse:
    """Send a user message and return or stream the AI assistant's response."""
    service = ChatService(db, task_router)
    if payload.stream:
        return StreamingResponse(
            service.stream_message(
                conversation_id=conversation_id,
                user_id=current_user.id,
                content=payload.content,
                attachment_ids=payload.attachment_ids,
            ),
            media_type="text/event-stream",
        )
    return await service.send_message(
        conversation_id=conversation_id,
        user_id=current_user.id,
        content=payload.content,
        attachment_ids=payload.attachment_ids,
    )
