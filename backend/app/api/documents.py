import logging
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.config import settings
from app.database import get_db
from app.models import ChatSession, Document, DocumentCategory, DocumentChunk, ExtractedEntity, Summary, User
from app.repositories.documents import get_owned_document
from app.schemas.documents import DocumentDetail, DocumentList, DocumentOut, UploadError, UploadResponse
from app.services import pipeline, vector_store
from app.utils import files as fu

logger = logging.getLogger("nexalingo.documents")
router = APIRouter(prefix="/api/documents", tags=["Documents"])


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_documents(
    background: BackgroundTasks,
    files: list[UploadFile] = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if len(files) > settings.max_files_per_upload:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"You can upload at most {settings.max_files_per_upload} files at once.")
    created: list[Document] = []
    errors: list[UploadError] = []
    for f in files:
        display = fu.sanitize_filename(f.filename or "document")
        ext = fu.file_extension(display)
        try:
            if ext not in settings.allowed_extension_set:
                raise fu.FileValidationError(f"Unsupported file type '.{ext}'. Allowed: {', '.join(sorted(settings.allowed_extension_set))}.")
            data = await _read_limited(f)
            fu.validate_content(ext, data)
        except fu.FileValidationError as exc:
            errors.append(UploadError(filename=display, detail=str(exc)))
            continue
        stored = fu.new_stored_name(ext)
        (fu.user_upload_dir(user.id) / stored).write_bytes(data)
        doc = Document(
            user_id=user.id, filename=display, stored_name=stored, file_type="jpg" if ext == "jpeg" else ext,
            mime_type=fu.MIME_BY_EXT.get(ext, "application/octet-stream"), file_size=len(data), sha256=fu.sha256_hex(data), status="uploaded",
        )
        db.add(doc)
        created.append(doc)
    db.commit()
    for d in created:
        db.refresh(d)
        background.add_task(pipeline.process_document, d.id)
    return UploadResponse(documents=[DocumentOut.model_validate(d) for d in created], errors=errors)


async def _read_limited(f: UploadFile) -> bytes:
    limit = settings.max_upload_bytes
    buf = bytearray()
    while chunk := await f.read(1024 * 1024):
        buf.extend(chunk)
        if len(buf) > limit:
            raise fu.FileValidationError(f"File exceeds the {settings.max_upload_mb} MB size limit.")
    return bytes(buf)


@router.get("", response_model=DocumentList)
def list_documents(
    q: str | None = Query(None, max_length=200),
    status_: str | None = Query(None, alias="status"),
    file_type: str | None = None,
    category: str | None = None,
    sort: str = Query("newest", pattern="^(newest|oldest|name|size)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Document).where(Document.user_id == user.id).options(selectinload(Document.category))
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(Document.filename).like(like))
    if status_:
        stmt = stmt.where(Document.status == status_)
    if file_type:
        stmt = stmt.where(Document.file_type == file_type.lower())
    if category:
        stmt = stmt.join(DocumentCategory, DocumentCategory.document_id == Document.id).where(DocumentCategory.category == category)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    order = {"newest": Document.created_at.desc(), "oldest": Document.created_at.asc(), "name": func.lower(Document.filename), "size": Document.file_size.desc()}[sort]
    items = db.scalars(stmt.order_by(order, Document.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return DocumentList(items=[DocumentOut.model_validate(d) for d in items], total=total or 0, page=page, page_size=page_size)


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(document_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = get_owned_document(db, user.id, document_id)
    out = DocumentDetail.model_validate(doc)
    out.summary_count = db.scalar(select(func.count()).select_from(Summary).where(Summary.document_id == doc.id)) or 0
    out.entity_count = db.scalar(select(func.count()).select_from(ExtractedEntity).where(ExtractedEntity.document_id == doc.id)) or 0
    out.chunk_count = db.scalar(select(func.count()).select_from(DocumentChunk).where(DocumentChunk.document_id == doc.id)) or 0
    return out


@router.get("/{document_id}/text")
def get_document_text(document_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = get_owned_document(db, user.id, document_id)
    return {
        "document_id": doc.id,
        "pages": [
            {"page_number": p.page_number, "text": p.text, "method": p.extraction_method, "ocr_confidence": p.ocr_confidence, "estimated_pagination": p.estimated_pagination}
            for p in doc.pages
        ],
    }


@router.get("/{document_id}/download")
def download_document(document_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = get_owned_document(db, user.id, document_id)
    path = fu.user_upload_dir(user.id) / doc.stored_name
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The original file is no longer available.")
    return FileResponse(path, media_type=doc.mime_type, filename=fu.safe_download_name(doc.filename))


@router.post("/{document_id}/process", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
def reprocess_document(document_id: int, background: BackgroundTasks, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = get_owned_document(db, user.id, document_id)
    if doc.status == "processing":
        raise HTTPException(status.HTTP_409_CONFLICT, "This document is already being processed.")
    doc.status, doc.error_message = "processing", None
    db.commit()
    background.add_task(pipeline.process_document, doc.id)
    return doc


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Delete the document, its derived rows, its vectors and the original file."""
    doc = get_owned_document(db, user.id, document_id)
    stored: Path = fu.user_upload_dir(user.id) / doc.stored_name
    # drop the document from chat sessions' scope; sessions that only referenced it are removed
    for session in db.scalars(select(ChatSession).where(ChatSession.user_id == user.id)):
        if doc.id in (session.document_ids or []):
            remaining = [i for i in session.document_ids if i != doc.id]
            if remaining:
                session.document_ids = remaining
            else:
                db.delete(session)
    db.delete(doc)
    db.commit()
    vector_store.delete(user.id, document_id)
    stored.unlink(missing_ok=True)
