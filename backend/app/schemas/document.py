"""Pydantic schemas for uploaded documents and image attachments."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DocumentResponse(BaseModel):
    """Public metadata for an uploaded document or image."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    is_image: bool
    status: str
    text_preview: str | None = None
    created_at: datetime


class DocumentListResponse(BaseModel):
    """Paginated list of user documents."""

    items: list[DocumentResponse]
    total: int
    limit: int
    offset: int
