"""Pydantic schemas for conversations and chat messages."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ConversationCreateRequest(BaseModel):
    """Create conversation payload."""

    title: str = Field(default="New Conversation", min_length=1, max_length=200)


class ConversationUpdateRequest(BaseModel):
    """Rename conversation payload."""

    title: str = Field(..., min_length=1, max_length=200)


class ConversationResponse(BaseModel):
    """Summary representation of a conversation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    """Public representation of a chat message."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: Literal["system", "user", "assistant"]
    content: str
    provider: str | None = None
    model: str | None = None
    tokens: int = 0
    created_at: datetime


class ConversationDetailResponse(ConversationResponse):
    """Conversation with ordered message history."""

    messages: list[MessageResponse]


class ConversationListResponse(BaseModel):
    """Paginated list of user conversations."""

    items: list[ConversationResponse]
    total: int
    limit: int
    offset: int


class SendMessageRequest(BaseModel):
    """Send message payload supporting standard or SSE streaming response."""

    content: str = Field(..., min_length=1, max_length=16000)
    stream: bool = Field(default=False)
    attachment_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)


class ChatTurnResponse(BaseModel):
    """Non-streaming response containing the persisted user and assistant messages."""

    user_message: MessageResponse
    assistant_message: MessageResponse
