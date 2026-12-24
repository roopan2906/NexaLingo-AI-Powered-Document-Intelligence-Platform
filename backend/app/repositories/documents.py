"""Data access helpers enforcing per-user ownership.

A document that exists but belongs to someone else is reported exactly like a missing one (404), so
document ids cannot be probed.
"""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, ProcessingHistory
from app.utils.timeutils import utcnow


def get_owned_document(db: Session, user_id: int, document_id: int) -> Document:
    doc = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user_id))
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return doc


def get_owned_documents(db: Session, user_id: int, document_ids: list[int], require_processed: bool = True) -> list[Document]:
    ids = list(dict.fromkeys(document_ids))
    docs = list(db.scalars(select(Document).where(Document.id.in_(ids), Document.user_id == user_id)))
    if len(docs) != len(ids):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "One or more documents were not found.")
    if require_processed:
        pending = [d.filename for d in docs if d.status != "processed"]
        if pending:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Document not ready (still processing or failed): {', '.join(pending)}")
    order = {i: n for n, i in enumerate(ids)}
    return sorted(docs, key=lambda d: order[d.id])


def log_usage(db: Session, user_id: int, stage: str, document_id: int | None = None, status_: str = "completed", duration_ms: int = 0, message: str | None = None) -> None:
    db.add(ProcessingHistory(user_id=user_id, document_id=document_id, stage=stage, status=status_, duration_ms=duration_ms, message=message, created_at=utcnow()))
    db.commit()


def page_tuples(doc: Document) -> list[tuple[int, str]]:
    return [(p.page_number, p.text) for p in doc.pages if p.text and p.text.strip()]
