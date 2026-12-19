import time
from datetime import datetime, time as dtime, timedelta

import numpy as np
from fastapi import APIRouter, Depends
from sklearn.feature_extraction.text import TfidfVectorizer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import Document, DocumentCategory, DocumentChunk, User
from app.repositories.documents import get_owned_documents, log_usage
from app.schemas.requests import SearchRequest
from app.services import rag_service
from app.utils.text import STOPWORDS, clean_excerpt, content_tokens

router = APIRouter(prefix="/api/search", tags=["Semantic Search"])


def _filtered_documents(db: Session, user: User, body: SearchRequest) -> list[Document]:
    if body.document_ids:
        docs = get_owned_documents(db, user.id, body.document_ids, require_processed=False)
        return [d for d in docs if d.status == "processed"]
    stmt = select(Document).where(Document.user_id == user.id, Document.status == "processed")
    if body.document_name:
        stmt = stmt.where(func.lower(Document.filename).like(f"%{body.document_name.lower()}%"))
    if body.file_type:
        stmt = stmt.where(Document.file_type == body.file_type.lower().lstrip("."))
    if body.category:
        stmt = stmt.join(DocumentCategory, DocumentCategory.document_id == Document.id).where(DocumentCategory.category == body.category)
    if body.uploaded_after:
        stmt = stmt.where(Document.created_at >= datetime.combine(body.uploaded_after, dtime.min))
    if body.uploaded_before:
        stmt = stmt.where(Document.created_at < datetime.combine(body.uploaded_before, dtime.min) + timedelta(days=1))
    return list(db.scalars(stmt))


@router.post("/semantic")
def search(body: SearchRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    start = time.perf_counter()
    docs = _filtered_documents(db, user, body)
    ids = [d.id for d in docs]
    if not ids:
        return {"query": body.query, "mode": body.mode, "total": 0, "results": [], "searched_documents": 0, "engine": None}
    if body.mode == "keyword":
        results, engine = _keyword(db, user.id, ids, body.query, body.top_k), "tf-idf keyword"
    else:
        hits, engine = rag_service.retrieve(db, user.id, ids, body.query, top_k=body.top_k)
        results = [{"document_id": h["document_id"], "document_name": h["document_name"], "page": h["page"], "section": h["section"], "text": h["text"], "score": h["score"]} for h in hits]
    cats = {c.document_id: c.category for c in db.scalars(select(DocumentCategory).where(DocumentCategory.document_id.in_(ids)))}
    for r in results:
        r["category"] = cats.get(r["document_id"])
        r["snippet"] = clean_excerpt(r["text"], 400)
        r["rank"] = results.index(r) + 1
    log_usage(db, user.id, "search", None, duration_ms=int((time.perf_counter() - start) * 1000))
    return {"query": body.query, "mode": body.mode, "total": len(results), "results": results, "searched_documents": len(ids), "engine": engine,
            "note": None if engine != "hashing-bow" else "Lexical embedding fallback is active: results match on shared words and phrases, not meaning."}


def _keyword(db: Session, user_id: int, ids: list[int], query: str, top_k: int) -> list[dict]:
    chunks = list(db.scalars(select(DocumentChunk).where(DocumentChunk.user_id == user_id, DocumentChunk.document_id.in_(ids))))
    if not chunks:
        return []
    names = {d.id: d.filename for d in db.scalars(select(Document).where(Document.id.in_(ids)))}
    vec = TfidfVectorizer(analyzer=content_tokens, sublinear_tf=True)
    try:
        X = vec.fit_transform([c.text for c in chunks])
    except ValueError:
        return []
    q = vec.transform([query])
    scores = (X @ q.T).toarray().ravel()
    phrase = query.strip().lower()
    scores = scores + np.array([0.25 if phrase in c.text.lower() else 0.0 for c in chunks])
    order = np.argsort(-scores)[:top_k]
    return [
        {"document_id": chunks[i].document_id, "document_name": names.get(chunks[i].document_id, ""), "page": chunks[i].page_number, "section": chunks[i].section, "text": chunks[i].text, "score": round(float(scores[i]), 4)}
        for i in order if scores[i] > 0
    ]
