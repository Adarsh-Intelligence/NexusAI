"""Business logic for multi-turn chat, context window management, and SSE streaming."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncIterator
from typing import Literal, cast

from sqlalchemy.orm import Session

from app.ai.base import AIMessage
from app.ai.router import TaskRouter
from app.core.exceptions import NotFoundError
from app.models.conversation import Conversation
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.document_repository import DocumentRepository
from app.schemas.conversation import ChatTurnResponse, MessageResponse

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "You are NexusAI, an intelligent research and knowledge assistant built by Adarsh. "
    "If asked 'Who is Adarsh?', explain that Adarsh is the creator and developer of NexusAI "
    "(github.com/Adarsh-Intelligence/NexusAI), an AI-powered knowledge, research, and "
    "reasoning platform. Provide clear, accurate, well-structured answers."
)
_CONTEXT_WINDOW_MESSAGES = 20


class ChatService:
    """Service coordinating user-owned conversations and AI-powered replies."""

    def __init__(self, db: Session, task_router: TaskRouter) -> None:
        self._db = db
        self._router = task_router
        self._repo = ConversationRepository(db)
        self._docs = DocumentRepository(db)

    def create_conversation(self, *, user_id: uuid.UUID, title: str) -> Conversation:
        """Create and persist a new conversation."""
        conversation = self._repo.create_conversation(user_id=user_id, title=title)
        self._db.commit()
        self._db.refresh(conversation)
        return conversation

    def list_conversations(
        self,
        *,
        user_id: uuid.UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Conversation], int]:
        """List conversations owned by the user."""
        return self._repo.list_conversations(user_id=user_id, limit=limit, offset=offset)

    def get_conversation(
        self,
        conversation_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
    ) -> Conversation:
        """Fetch an owned conversation with its messages."""
        conversation = self._repo.get_owned_conversation(
            conversation_id,
            user_id=user_id,
            with_messages=True,
        )
        if conversation is None:
            raise NotFoundError("Conversation not found.")
        return conversation

    def delete_conversation(
        self,
        conversation_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
    ) -> None:
        """Delete an owned conversation."""
        conversation = self._repo.get_owned_conversation(conversation_id, user_id=user_id)
        if conversation is None:
            raise NotFoundError("Conversation not found.")
        self._repo.delete_conversation(conversation)
        self._db.commit()

    def _build_context_messages(
        self,
        conversation_id: uuid.UUID,
        *,
        attachment_context: str = "",
    ) -> list[AIMessage]:
        history = self._repo.get_recent_messages(
            conversation_id=conversation_id,
            limit=_CONTEXT_WINDOW_MESSAGES,
        )
        system_content = _SYSTEM_PROMPT
        if attachment_context:
            system_content = f"{_SYSTEM_PROMPT}\n\n{attachment_context}"
        messages: list[AIMessage] = [AIMessage(role="system", content=system_content)]
        for msg in history:
            role = cast(Literal["system", "user", "assistant"], msg.role)
            if role in ("user", "assistant", "system"):
                messages.append(AIMessage(role=role, content=msg.content))
        return messages

    def _resolve_attachment_context(
        self,
        *,
        user_id: uuid.UUID,
        attachment_ids: list[uuid.UUID],
    ) -> tuple[str, str]:
        """Return `(attachment_display_prefix, system_context_block)` for owned attachments."""
        if not attachment_ids:
            return "", ""
        docs = self._docs.get_owned_documents_by_ids(attachment_ids, user_id=user_id)
        if not docs:
            return "", ""

        labels = [f"[{'Image' if d.is_image else 'Document'}: {d.filename}]" for d in docs]
        display_prefix = " ".join(labels) + "\n"

        ctx_parts: list[str] = ["Attached user files for this turn:"]
        for d in docs:
            if d.is_image:
                ctx_parts.append(
                    f"- Image '{d.filename}' ({d.content_type}, {d.size_bytes} bytes) was attached."
                )
            elif d.extracted_text:
                excerpt = d.extracted_text[:8000]
                ctx_parts.append(f"- Document '{d.filename}':\n{excerpt}")
            else:
                ctx_parts.append(f"- Document '{d.filename}' (no extractable text).")
        return display_prefix, "\n".join(ctx_parts)

    async def send_message(
        self,
        *,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        content: str,
        attachment_ids: list[uuid.UUID] | None = None,
    ) -> ChatTurnResponse:
        """Persist user message, generate AI reply via TaskRouter, and persist reply."""
        conversation = self._repo.get_owned_conversation(conversation_id, user_id=user_id)
        if conversation is None:
            raise NotFoundError("Conversation not found.")

        if conversation.title == "New Conversation":
            conversation.title = content.strip()[:80] or "New Conversation"

        display_prefix, attachment_ctx = self._resolve_attachment_context(
            user_id=user_id,
            attachment_ids=attachment_ids or [],
        )
        stored_content = f"{display_prefix}{content}" if display_prefix else content

        user_msg = self._repo.add_message(
            conversation=conversation,
            role="user",
            content=stored_content,
        )
        self._db.commit()
        self._db.refresh(user_msg)

        ai_messages = self._build_context_messages(
            conversation.id,
            attachment_context=attachment_ctx,
        )
        llm_resp = await self._router.generate_for_task("rag_generation", ai_messages)

        assistant_msg = self._repo.add_message(
            conversation=conversation,
            role="assistant",
            content=llm_resp.content,
            provider=llm_resp.provider,
            model=llm_resp.model,
            tokens=llm_resp.usage.total_tokens,
        )
        self._db.commit()
        self._db.refresh(assistant_msg)

        return ChatTurnResponse(
            user_message=MessageResponse.model_validate(user_msg),
            assistant_message=MessageResponse.model_validate(assistant_msg),
        )

    async def stream_message(
        self,
        *,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        content: str,
    ) -> AsyncIterator[str]:
        """Persist user message and yield SSE events for the AI response."""
        conversation = self._repo.get_owned_conversation(conversation_id, user_id=user_id)
        if conversation is None:
            raise NotFoundError("Conversation not found.")

        if conversation.title == "New Conversation":
            conversation.title = content.strip()[:80] or "New Conversation"

        user_msg = self._repo.add_message(
            conversation=conversation,
            role="user",
            content=content,
        )
        self._db.commit()
        self._db.refresh(user_msg)

        ai_messages = self._build_context_messages(conversation.id)
        parts: list[str] = []
        provider_name: str | None = None
        model_name: str | None = None
        total_tokens = 0

        async for chunk in self._router.stream_for_task("rag_generation", ai_messages):
            provider_name = chunk.provider
            model_name = chunk.model
            if chunk.delta:
                parts.append(chunk.delta)
                payload = json.dumps({"delta": chunk.delta, "provider": chunk.provider})
                yield f"event: chunk\ndata: {payload}\n\n"
            if chunk.done and chunk.usage is not None:
                total_tokens = chunk.usage.total_tokens

        full_content = "".join(parts)
        assistant_msg = self._repo.add_message(
            conversation=conversation,
            role="assistant",
            content=full_content,
            provider=provider_name,
            model=model_name,
            tokens=total_tokens,
        )
        self._db.commit()
        self._db.refresh(assistant_msg)

        done_payload = json.dumps(
            {
                "message_id": str(assistant_msg.id),
                "provider": provider_name,
                "model": model_name,
                "tokens": total_tokens,
            }
        )
        yield f"event: done\ndata: {done_payload}\n\n"
