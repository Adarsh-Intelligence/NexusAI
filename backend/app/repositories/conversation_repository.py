"""Data access repository for Conversation and Message entities."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.conversation import Conversation, Message
from app.models.user import utc_now


class ConversationRepository:
    """Repository encapsulating database operations for user conversations and messages."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def create_conversation(self, *, user_id: uuid.UUID, title: str) -> Conversation:
        """Create and flush a new conversation owned by user_id."""
        conversation = Conversation(user_id=user_id, title=title.strip() or "New Conversation")
        self._db.add(conversation)
        self._db.flush()
        return conversation

    def get_owned_conversation(
        self,
        conversation_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        with_messages: bool = False,
    ) -> Conversation | None:
        """Fetch a conversation only if it belongs to user_id."""
        stmt = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
        if with_messages:
            stmt = stmt.options(selectinload(Conversation.messages))
        return self._db.scalar(stmt)

    def list_conversations(
        self,
        *,
        user_id: uuid.UUID,
        query: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Conversation], int]:
        """Return paginated conversations owned by user_id, optionally filtered by title."""
        filters = [Conversation.user_id == user_id]
        if query and query.strip():
            filters.append(Conversation.title.ilike(f"%{query.strip()}%"))

        total_stmt = select(func.count()).select_from(Conversation).where(*filters)
        total = int(self._db.scalar(total_stmt) or 0)

        items_stmt = (
            select(Conversation)
            .where(*filters)
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list(self._db.scalars(items_stmt).all())
        return items, total

    def rename_conversation(self, conversation: Conversation, *, title: str) -> Conversation:
        """Update conversation title and timestamp."""
        conversation.title = title.strip()
        conversation.updated_at = utc_now()
        self._db.flush()
        return conversation

    def delete_conversation(self, conversation: Conversation) -> None:
        """Delete a conversation and cascade-delete its messages."""
        self._db.delete(conversation)
        self._db.flush()

    def add_message(
        self,
        *,
        conversation: Conversation,
        role: str,
        content: str,
        provider: str | None = None,
        model: str | None = None,
        tokens: int = 0,
    ) -> Message:
        """Append a message to a conversation and update its timestamp."""
        message = Message(
            conversation_id=conversation.id,
            role=role,
            content=content,
            provider=provider,
            model=model,
            tokens=tokens,
        )
        self._db.add(message)
        conversation.updated_at = utc_now()
        self._db.flush()
        return message

    def get_recent_messages(
        self,
        *,
        conversation_id: uuid.UUID,
        limit: int = 20,
    ) -> list[Message]:
        """Return the most recent N messages in chronological order."""
        stmt = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
        recent = list(self._db.scalars(stmt).all())
        recent.reverse()
        return recent
