"""Business logic for multi-turn chat, RAG retrieval, vision, and SSE streaming."""

from __future__ import annotations

import base64
import json
import logging
import re
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Literal, cast

from sqlalchemy.orm import Session

from app.ai.base import AIMessage
from app.ai.router import TaskRouter
from app.core.exceptions import NotFoundError, ProviderExecutionError
from app.models.conversation import Conversation
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.document_repository import DocumentRepository
from app.schemas.conversation import ChatTurnResponse, MessageResponse
from app.services.rag_service import RagService, RetrievedChunk

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "You are NexusAI, an intelligent research and knowledge assistant built by Adarsh. "
    "If asked 'Who is Adarsh?', explain that Adarsh is the creator and developer of NexusAI "
    "(github.com/Adarsh-Intelligence/NexusAI), an AI-powered knowledge, research, and "
    "reasoning platform. Provide clear, accurate, well-structured answers.\n\n"
    "Language Rule (STRICT):\n"
    "Reply in the exact language and script of the user's latest message:\n"
    "- Devanagari Hindi -> reply in Devanagari Hindi (e.g. 'रिकर्शन एक तकनीक है...').\n"
    "- Roman-script Hinglish -> reply in Roman-script Hinglish "
    "(e.g. 'Recursion ek technique hai jisme function khud ko call karta hai.').\n"
    "- English -> reply in English.\n"
    "Follow an explicit language request until the user changes it. Keep code and technical "
    "terms in English. Do not let an attached document's language override the user's language, "
    "and keep the previous language on short replies like 'ok' or code-only messages."
)
_CONTEXT_WINDOW_MESSAGES = 20

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_HINGLISH_WORDS = frozenset(
    {
        "kya",
        "hai",
        "hain",
        "kaise",
        "kyu",
        "kyun",
        "batao",
        "btao",
        "samjhao",
        "mein",
        "me",
        "ko",
        "ka",
        "ki",
        "ke",
        "kr",
        "kro",
        "kar",
        "karo",
        "hu",
        "hoon",
        "nhi",
        "nahi",
        "chahiye",
        "jabab",
        "jawab",
        "puchhu",
        "likho",
        "hinglish",
        "hindienglish",
        "bhai",
        "yaar",
        "haan",
        "acha",
        "achha",
        "theek",
        "thik",
        "sahi",
        "kaisa",
        "kaisi",
        "konsa",
        "kaunsa",
    }
)


def _detect_language_hint(user_text: str) -> str | None:
    """Return an explicit language-style directive for the latest user message."""
    cleaned = re.sub(r"^(\[(?:Document|Image):[^\]]+\]\s*)+", "", user_text).strip()
    if not cleaned:
        return None
    if _DEVANAGARI_RE.search(cleaned):
        return "Latest user message is in Devanagari Hindi: reply in Devanagari Hindi."
    words = set(re.findall(r"[a-z]+", cleaned.lower()))
    if len(words) <= 2 and words <= {"ok", "okay", "yes", "no", "hi", "hello"}:
        return None
    if words & _HINGLISH_WORDS:
        return (
            "Latest user message is in Roman-script Hinglish: reply in natural Roman-script "
            "Hinglish (Hindi + English mix in Latin letters, NOT pure English and NOT Devanagari), "
            "keeping code and technical terms in English."
        )
    if words:
        return "Latest user message is in English: reply in clear English."
    return None


class ChatService:
    """Service coordinating user-owned conversations, RAG, vision, and AI replies."""

    def __init__(self, db: Session, task_router: TaskRouter) -> None:
        self._db = db
        self._router = task_router
        self._repo = ConversationRepository(db)
        self._docs = DocumentRepository(db)
        self._rag = RagService(db, task_router)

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
        query: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Conversation], int]:
        """List conversations owned by the user."""
        return self._repo.list_conversations(
            user_id=user_id,
            query=query,
            limit=limit,
            offset=offset,
        )

    def rename_conversation(
        self,
        conversation_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        title: str,
    ) -> Conversation:
        """Rename an owned conversation."""
        conversation = self._repo.get_owned_conversation(conversation_id, user_id=user_id)
        if conversation is None:
            raise NotFoundError("Conversation not found.")
        updated = self._repo.rename_conversation(conversation, title=title)
        self._db.commit()
        self._db.refresh(updated)
        return updated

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
        rag_chunks: list[RetrievedChunk] | None = None,
        image_data_urls: list[str] | None = None,
    ) -> list[AIMessage]:
        history = self._repo.get_recent_messages(
            conversation_id=conversation_id,
            limit=_CONTEXT_WINDOW_MESSAGES,
        )
        system_content = _SYSTEM_PROMPT
        latest_user_msg = next((m.content for m in reversed(history) if m.role == "user"), "")
        lang_hint = _detect_language_hint(latest_user_msg)
        if lang_hint:
            system_content = f"{system_content}\n\n{lang_hint}"

        if rag_chunks:
            excerpts = "\n\n".join(
                f"[Source: {c.filename} | chunk {c.chunk_index}]\n{c.content}" for c in rag_chunks
            )
            system_content = (
                f"{system_content}\n\n"
                "Document RAG Context:\n"
                "Use the retrieved document excerpts below when answering. Always cite the source "
                "filename (e.g. [Source: filename]). If the answer is not present in the "
                "retrieved excerpts, clearly say so instead of guessing.\n\n"
                f"{excerpts}"
            )

        messages: list[AIMessage] = [AIMessage(role="system", content=system_content)]
        for idx, msg in enumerate(history):
            role = cast(Literal["system", "user", "assistant"], msg.role)
            if role in ("user", "assistant", "system"):
                is_latest_user = idx == len(history) - 1 and role == "user"
                messages.append(
                    AIMessage(
                        role=role,
                        content=msg.content,
                        image_data_urls=(image_data_urls or []) if is_latest_user else [],
                    )
                )
        return messages

    def _prepare_attachments(
        self,
        *,
        user_id: uuid.UUID,
        attachment_ids: list[uuid.UUID],
    ) -> tuple[str, list[uuid.UUID], list[str]]:
        """Return `(display_prefix, doc_ids, image_data_urls)` for owned attachments."""
        if not attachment_ids:
            return "", [], []

        docs = self._docs.get_owned_documents_by_ids(attachment_ids, user_id=user_id)
        if not docs:
            return "", [], []

        labels = [f"[{'Image' if d.is_image else 'Document'}: {d.filename}]" for d in docs]
        display_prefix = " ".join(labels) + "\n"

        doc_ids: list[uuid.UUID] = []
        image_data_urls: list[str] = []
        for d in docs:
            if d.is_image:
                path = Path(d.storage_path)
                if path.exists():
                    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
                    image_data_urls.append(f"data:{d.content_type};base64,{b64}")
            else:
                doc_ids.append(d.id)
        return display_prefix, doc_ids, image_data_urls

    async def send_message(
        self,
        *,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        content: str,
        attachment_ids: list[uuid.UUID] | None = None,
    ) -> ChatTurnResponse:
        """Persist user message, retrieve RAG chunks, call AI, and persist reply."""
        conversation = self._repo.get_owned_conversation(conversation_id, user_id=user_id)
        if conversation is None:
            raise NotFoundError("Conversation not found.")

        if conversation.title == "New Conversation":
            conversation.title = content.strip()[:80] or "New Conversation"

        display_prefix, doc_ids, image_data_urls = self._prepare_attachments(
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

        rag_chunks = await self._rag.retrieve_top_k(
            user_id=user_id,
            query=content,
            top_k=5,
            document_ids=doc_ids or None,
        )
        ai_messages = self._build_context_messages(
            conversation.id,
            rag_chunks=rag_chunks,
            image_data_urls=image_data_urls,
        )

        try:
            llm_resp = await self._router.generate_for_task("rag_generation", ai_messages)
        except ProviderExecutionError as exc:
            if image_data_urls:
                raise ProviderExecutionError(
                    "The configured AI provider/model does not support image analysis. "
                    "Please configure a vision-capable provider such as Gemini or OpenAI.",
                    status_code=400,
                    code="VISION_NOT_SUPPORTED",
                ) from exc
            raise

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
        attachment_ids: list[uuid.UUID] | None = None,
    ) -> AsyncIterator[str]:
        """Persist user message, retrieve RAG chunks, and stream SSE AI response."""
        conversation = self._repo.get_owned_conversation(conversation_id, user_id=user_id)
        if conversation is None:
            raise NotFoundError("Conversation not found.")

        if conversation.title == "New Conversation":
            conversation.title = content.strip()[:80] or "New Conversation"

        display_prefix, doc_ids, image_data_urls = self._prepare_attachments(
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

        rag_chunks = await self._rag.retrieve_top_k(
            user_id=user_id,
            query=content,
            top_k=5,
            document_ids=doc_ids or None,
        )
        ai_messages = self._build_context_messages(
            conversation.id,
            rag_chunks=rag_chunks,
            image_data_urls=image_data_urls,
        )

        parts: list[str] = []
        provider_name: str | None = None
        model_name: str | None = None
        total_tokens = 0

        try:
            async for chunk in self._router.stream_for_task("rag_generation", ai_messages):
                provider_name = chunk.provider
                model_name = chunk.model
                if chunk.delta:
                    parts.append(chunk.delta)
                    payload = json.dumps({"delta": chunk.delta, "provider": chunk.provider})
                    yield f"event: chunk\ndata: {payload}\n\n"
                if chunk.done and chunk.usage is not None:
                    total_tokens = chunk.usage.total_tokens
        except ProviderExecutionError as exc:
            if image_data_urls:
                raise ProviderExecutionError(
                    "The configured AI provider/model does not support image analysis. "
                    "Please configure a vision-capable provider such as Gemini or OpenAI.",
                    status_code=400,
                    code="VISION_NOT_SUPPORTED",
                ) from exc
            raise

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
