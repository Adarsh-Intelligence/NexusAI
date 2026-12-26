"""Document and image upload validation, storage, and text extraction."""

from __future__ import annotations

import io
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from fastapi import UploadFile
from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, NotFoundError
from app.models.document import Document
from app.repositories.document_repository import DocumentRepository

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
_ALLOWED_TEXT_EXTS = frozenset({".txt", ".md", ".csv", ".json"})
_ALLOWED_DOC_EXTS = frozenset({".pdf", ".docx"}) | _ALLOWED_TEXT_EXTS
_ALLOWED_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")

_DEFAULT_UPLOAD_ROOT = Path(__file__).resolve().parents[2] / "uploads"


def _sanitize_filename(raw_name: str | None) -> str:
    base = Path(raw_name or "upload").name
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._")
    return cleaned[:120] or "upload"


def _extract_text_from_bytes(ext: str, data: bytes) -> str:
    if ext == ".pdf":
        reader = PdfReader(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n\n".join(p.strip() for p in pages if p.strip())
    if ext == ".docx":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            xml_bytes = archive.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        paragraphs: list[str] = []
        for para in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"):
            texts = [
                node.text
                for node in para.iter(
                    "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
                )
                if node.text
            ]
            if texts:
                paragraphs.append("".join(texts).strip())
        return "\n\n".join(p for p in paragraphs if p)
    return data.decode("utf-8", errors="replace").strip()


class DocumentService:
    """Service managing file uploads, validation, extraction, and ownership."""

    def __init__(self, db: Session, *, upload_root: Path | None = None) -> None:
        self._db = db
        self._repo = DocumentRepository(db)
        self._upload_root = upload_root or _DEFAULT_UPLOAD_ROOT

    async def upload_file(self, *, user_id: uuid.UUID, file: UploadFile) -> Document:
        """Validate, store, and extract text from an uploaded document or image."""
        safe_name = _sanitize_filename(file.filename)
        ext = Path(safe_name).suffix.lower()
        is_image = ext in _ALLOWED_IMAGE_EXTS
        is_doc = ext in _ALLOWED_DOC_EXTS

        if not (is_image or is_doc):
            raise BadRequestError(
                "Unsupported file type. Allowed: PDF, DOCX, TXT, MD, CSV, JSON, "
                "PNG, JPG, WEBP, GIF."
            )

        data = await file.read()
        if not data:
            raise BadRequestError("Uploaded file is empty.")
        if len(data) > MAX_UPLOAD_BYTES:
            raise BadRequestError("File exceeds maximum allowed size of 10 MB.")

        extracted_text: str | None = None
        if is_doc:
            try:
                extracted_text = _extract_text_from_bytes(ext, data)
            except Exception as exc:
                raise BadRequestError("Could not parse document contents.") from exc

        user_dir = self._upload_root / str(user_id)
        user_dir.mkdir(parents=True, exist_ok=True)
        dest_path = user_dir / f"{uuid.uuid4()}_{safe_name}"
        dest_path.write_bytes(data)

        content_type = file.content_type or "application/octet-stream"
        doc = self._repo.create(
            user_id=user_id,
            filename=safe_name,
            content_type=content_type,
            size_bytes=len(data),
            storage_path=str(dest_path),
            is_image=is_image,
            extracted_text=extracted_text,
        )
        self._db.commit()
        self._db.refresh(doc)
        return doc

    def list_documents(
        self,
        *,
        user_id: uuid.UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Document], int]:
        """List documents owned by user_id."""
        return self._repo.list_documents(user_id=user_id, limit=limit, offset=offset)

    def get_document(self, document_id: uuid.UUID, *, user_id: uuid.UUID) -> Document:
        """Fetch an owned document by ID."""
        doc = self._repo.get_owned_document(document_id, user_id=user_id)
        if doc is None:
            raise NotFoundError("Document not found.")
        return doc

    def delete_document(self, document_id: uuid.UUID, *, user_id: uuid.UUID) -> None:
        """Delete an owned document and remove its file from disk."""
        doc = self._repo.get_owned_document(document_id, user_id=user_id)
        if doc is None:
            raise NotFoundError("Document not found.")

        file_path = Path(doc.storage_path)
        self._repo.delete(doc)
        self._db.commit()
        if file_path.exists():
            file_path.unlink(missing_ok=True)
