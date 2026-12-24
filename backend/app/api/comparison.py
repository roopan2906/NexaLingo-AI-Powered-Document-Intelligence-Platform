import time

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import DocumentComparison, ExtractedEntity, User
from app.repositories.documents import get_owned_documents, log_usage, page_tuples
from app.schemas.requests import CompareRequest
from app.services import comparison_service

router = APIRouter(prefix="/api/comparison", tags=["Document Comparison"])


def _entities(db: Session, doc_id: int) -> list[dict]:
    return [{"category": e.category, "text": e.text} for e in db.scalars(select(ExtractedEntity).where(ExtractedEntity.document_id == doc_id))]


@router.post("/compare", status_code=status.HTTP_201_CREATED)
def compare(body: CompareRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a, b = get_owned_documents(db, user.id, [body.document_a_id, body.document_b_id])
    start = time.perf_counter()
    try:
        result = comparison_service.compare_documents(page_tuples(a), page_tuples(b), _entities(db, a.id), _entities(db, b.id))
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    result["document_a"] = {"id": a.id, "name": a.filename}
    result["document_b"] = {"id": b.id, "name": b.filename}
    row = DocumentComparison(user_id=user.id, document_a_id=a.id, document_b_id=b.id, similarity=result["similarity"], summary=result["summary"], result=result)
    db.add(row)
    db.commit()
    db.refresh(row)
    log_usage(db, user.id, "comparison", a.id, duration_ms=int((time.perf_counter() - start) * 1000))
    return {"id": row.id, "created_at": row.created_at, **result}


@router.get("/history")
def history(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(DocumentComparison).where(DocumentComparison.user_id == user.id).order_by(DocumentComparison.created_at.desc()).limit(50))
    return [{"id": r.id, "similarity": r.similarity, "summary": r.summary, "created_at": r.created_at, "document_a": r.result.get("document_a"), "document_b": r.result.get("document_b")} for r in rows]


@router.get("/{comparison_id}")
def get_comparison(comparison_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(DocumentComparison).where(DocumentComparison.id == comparison_id, DocumentComparison.user_id == user.id))
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comparison not found.")
    return {"id": row.id, "created_at": row.created_at, **row.result}
