"""Data access repository for Document entities."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.document import Document


class DocumentRepository:
    """Repository encapsulating database operations for user documents."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def create(
        self,
        *,
        user_id: uuid.UUID,
        filename: str,
        content_type: str,
        size_bytes: int,
        storage_path: str,
        is_image: bool,
        extracted_text: str | None,
    ) -> Document:
        """Persist a new document record."""
        doc = Document(
            user_id=user_id,
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
            storage_path=storage_path,
            is_image=is_image,
            extracted_text=extracted_text,
            status="ready",
        )
        self._db.add(doc)
        self._db.flush()
        return doc

    def get_owned_document(
        self,
        document_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
    ) -> Document | None:
        """Fetch a document only if it belongs to user_id."""
        stmt = select(Document).where(Document.id == document_id, Document.user_id == user_id)
        return self._db.scalar(stmt)

    def get_owned_documents_by_ids(
        self,
        document_ids: list[uuid.UUID],
        *,
        user_id: uuid.UUID,
    ) -> list[Document]:
        """Fetch multiple documents owned by user_id."""
        if not document_ids:
            return []
        stmt = select(Document).where(
            Document.id.in_(document_ids),
            Document.user_id == user_id,
        )
        return list(self._db.scalars(stmt).all())

    def list_documents(
        self,
        *,
        user_id: uuid.UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Document], int]:
        """List documents owned by user_id with pagination."""
        total_stmt = select(func.count()).select_from(Document).where(Document.user_id == user_id)
        total = int(self._db.scalar(total_stmt) or 0)
        stmt = (
            select(Document)
            .where(Document.user_id == user_id)
            .order_by(Document.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list(self._db.scalars(stmt).all())
        return items, total

    def delete(self, document: Document) -> None:
        """Delete a document record."""
        self._db.delete(document)
        self._db.flush()
