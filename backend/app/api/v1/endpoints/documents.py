"""Document and image upload endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.ai.router import TaskRouter
from app.api.v1.dependencies import get_app_settings, get_current_user, get_db
from app.core.config import Settings
from app.models.document import Document
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.document import DocumentListResponse, DocumentResponse
from app.services.document_service import DocumentService
from app.services.rag_service import RagService

router = APIRouter(prefix="/documents", tags=["documents"])


def _to_response(doc: Document) -> DocumentResponse:
    preview = (
        (doc.extracted_text[:200] + "...")
        if doc.extracted_text and len(doc.extracted_text) > 200
        else doc.extracted_text
    )
    return DocumentResponse(
        id=doc.id,
        filename=doc.filename,
        content_type=doc.content_type,
        size_bytes=doc.size_bytes,
        is_image=doc.is_image,
        status=doc.status,
        text_preview=preview,
        created_at=doc.created_at,
    )


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a document or image attachment",
)
async def upload_document(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    file: Annotated[UploadFile, File(...)],
) -> DocumentResponse:
    """Upload a PDF, DOCX, TXT, MD, CSV, JSON, or image file and index chunks for RAG."""
    doc = await DocumentService(db).upload_file(user_id=current_user.id, file=file)
    task_router: TaskRouter = getattr(request.app.state, "task_router", None) or TaskRouter(
        settings
    )
    await RagService(db, task_router).index_document(doc)
    return _to_response(doc)


@router.get(
    "",
    response_model=DocumentListResponse,
    status_code=status.HTTP_200_OK,
    summary="List uploaded documents",
)
def list_documents(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DocumentListResponse:
    """List documents and images owned by the current user."""
    items, total = DocumentService(db).list_documents(
        user_id=current_user.id,
        limit=limit,
        offset=offset,
    )
    return DocumentListResponse(
        items=[_to_response(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    status_code=status.HTTP_200_OK,
    summary="Get uploaded document status and metadata",
)
def get_document(
    document_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DocumentResponse:
    """Fetch status and metadata for an uploaded document owned by the current user."""
    doc = DocumentService(db).get_document(document_id, user_id=current_user.id)
    return _to_response(doc)


@router.delete(
    "/{document_id}",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete an uploaded document",
)
def delete_document(
    document_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    """Delete an uploaded document owned by the current user."""
    DocumentService(db).delete_document(document_id, user_id=current_user.id)
    return MessageResponse(message="Document deleted successfully.")
