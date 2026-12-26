"""Document chunking, embedding, and top-k RAG retrieval service."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.ai.router import TaskRouter
from app.core.exceptions import ProviderExecutionError, ProviderNotConfiguredError
from app.models.document import Document
from app.repositories.document_repository import DocumentRepository

logger = logging.getLogger(__name__)

_FALLBACK_DIM = 64
_WORD_RE = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class RetrievedChunk:
    """Ranked document chunk returned by RAG retrieval."""

    document_id: uuid.UUID
    filename: str
    chunk_index: int
    content: str
    score: float


def chunk_text(text: str, *, chunk_size: int = 600, overlap: int = 100) -> list[str]:
    """Split text into overlapping chunks preferring word boundaries."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    length = len(cleaned)
    while start < length:
        end = min(start + chunk_size, length)
        if end < length:
            split_at = cleaned.rfind(" ", start + chunk_size // 2, end)
            if split_at > start:
                end = split_at
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= length:
            break
        start = max(end - overlap, start + 1)
    return chunks


def _fallback_lexical_embedding(text: str, *, dim: int = _FALLBACK_DIM) -> list[float]:
    """Deterministic multilingual hash embedding fallback when remote embed is unavailable."""
    vec = [0.0] * dim
    lowered = text.lower()
    tokens = _WORD_RE.findall(lowered)
    features = list(tokens)
    for token in tokens:
        if len(token) >= 3:
            for i in range(len(token) - 2):
                features.append(token[i : i + 3])
    if not features:
        return vec
    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=4).digest()
        idx = int.from_bytes(digest, "big") % dim
        vec[idx] += 1.0
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _keyword_overlap(query: str, content: str) -> float:
    q_tokens = set(_WORD_RE.findall(query.lower()))
    if not q_tokens:
        return 0.0
    c_tokens = set(_WORD_RE.findall(content.lower()))
    return len(q_tokens & c_tokens) / len(q_tokens)


class RagService:
    """Service managing document chunking, embedding storage, and top-k retrieval."""

    def __init__(self, db: Session, task_router: TaskRouter | None = None) -> None:
        self._db = db
        self._repo = DocumentRepository(db)
        self._router = task_router

    async def _embed_texts(self, texts: list[str]) -> list[list[float]]:
        if self._router is not None and texts:
            try:
                resp = await self._router.embed(texts)
                if len(resp.embeddings) == len(texts) and resp.dimensions > 0:
                    return resp.embeddings
            except (ProviderNotConfiguredError, ProviderExecutionError) as exc:
                logger.info(
                    "Falling back to local lexical embeddings",
                    extra={"reason": exc.code},
                )
        return [_fallback_lexical_embedding(t) for t in texts]

    async def index_document(self, doc: Document) -> int:
        """Chunk and embed an uploaded text document into document_chunks."""
        if doc.is_image or not doc.extracted_text:
            return 0
        chunks = chunk_text(doc.extracted_text)
        if not chunks:
            return 0
        vectors = await self._embed_texts(chunks)
        payload = [
            (idx, content, json.dumps(vec))
            for idx, (content, vec) in enumerate(zip(chunks, vectors, strict=True))
        ]
        self._repo.add_chunks(document_id=doc.id, user_id=doc.user_id, chunks=payload)
        self._db.commit()
        return len(payload)

    async def retrieve_top_k(
        self,
        *,
        user_id: uuid.UUID,
        query: str,
        top_k: int = 5,
        document_ids: list[uuid.UUID] | None = None,
    ) -> list[RetrievedChunk]:
        """Retrieve the top-k most relevant chunks owned by user_id."""
        rows = self._repo.list_user_chunks(user_id=user_id, document_ids=document_ids)
        if not rows:
            return []

        first_vec: list[float] = json.loads(rows[0][0].embedding_json)
        stored_dim = len(first_vec)

        query_vec: list[float]
        if stored_dim == _FALLBACK_DIM:
            query_vec = _fallback_lexical_embedding(query, dim=_FALLBACK_DIM)
        else:
            embedded = await self._embed_texts([query])
            query_vec = embedded[0]
            if len(query_vec) != stored_dim:
                query_vec = _fallback_lexical_embedding(query, dim=stored_dim)

        scored: list[RetrievedChunk] = []
        for chunk, filename in rows:
            vec: list[float] = json.loads(chunk.embedding_json)
            sem_score = cosine_similarity(query_vec, vec)
            kw_score = _keyword_overlap(query, chunk.content)
            combined = round((0.75 * sem_score) + (0.25 * kw_score), 6)
            scored.append(
                RetrievedChunk(
                    document_id=chunk.document_id,
                    filename=filename,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    score=combined,
                )
            )

        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:top_k]
