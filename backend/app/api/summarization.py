import time

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import Summary, User
from app.repositories.documents import get_owned_document, log_usage, page_tuples
from app.schemas.requests import SummarizeRequest
from app.services import summarizer, translation_service
from app.services.summarizer import SummarizationError

router = APIRouter(prefix="/api/summarization", tags=["Summarization"])


def _out(s: Summary) -> dict:
    return {
        "id": s.id, "document_id": s.document_id, "summary_type": s.summary_type, "length": s.length, "language": s.language,
        "content": s.content, "bullets": s.bullets, "sections": s.sections, "engine": s.engine, "meta": s.meta, "created_at": s.created_at,
    }


@router.post("/generate", status_code=status.HTTP_201_CREATED)
def generate_summary(body: SummarizeRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = get_owned_document(db, user.id, body.document_id)
    if doc.status != "processed":
        raise HTTPException(status.HTTP_409_CONFLICT, "The document has not finished processing yet.")
    start = time.perf_counter()
    try:
        result = summarizer.summarize(page_tuples(doc), body.summary_type, body.length)
    except SummarizationError as exc:
        log_usage(db, user.id, "summarization", doc.id, "failed", message=str(exc)[:300])
        code = status.HTTP_503_SERVICE_UNAVAILABLE if "could not be loaded" in str(exc) else status.HTTP_422_UNPROCESSABLE_ENTITY
        raise HTTPException(code, str(exc))

    language = doc.language or "en"
    meta = result["meta"]
    target = body.language
    if target and target != (doc.language or target):
        try:
            tr = lambda t: translation_service.translate(t, doc.language, target)["text"]  # noqa: E731
            result["content"] = tr(result["content"])
            result["bullets"] = [tr(b) for b in result["bullets"]]
            for sec in result["sections"]:
                if sec.get("content"):
                    sec["content"] = tr(sec["content"])
                if sec.get("bullets"):
                    sec["bullets"] = [tr(b) for b in sec["bullets"]]
            language = target
            meta["translated_with"] = translation_service.language_status()["model"]
        except (translation_service.TranslationUnavailable, translation_service.UnsupportedLanguage) as exc:
            meta["language_note"] = f"Output language '{target}' was requested but could not be produced: {exc} The summary is shown in the document language."
    summary = Summary(
        document_id=doc.id, user_id=user.id, summary_type=body.summary_type, length=body.length, language=language,
        content=result["content"], bullets=result["bullets"], sections=result["sections"], engine=result["engine"], meta=meta,
    )
    db.add(summary)
    db.commit()
    db.refresh(summary)
    log_usage(db, user.id, "summarization", doc.id, duration_ms=int((time.perf_counter() - start) * 1000))
    return _out(summary)


@router.get("/{document_id}")
def list_summaries(document_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = get_owned_document(db, user.id, document_id)
    rows = db.scalars(select(Summary).where(Summary.document_id == doc.id, Summary.user_id == user.id).order_by(Summary.created_at.desc(), Summary.id.desc()))
    return [_out(s) for s in rows]
