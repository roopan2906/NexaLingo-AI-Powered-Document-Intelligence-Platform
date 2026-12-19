from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import ChatMessage, ChatSession, Document, DocumentCategory, DocumentChunk, DocumentComparison, DocumentPage, ExtractedEntity, ProcessingHistory, Summary, User
from app.utils.timeutils import utcnow

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])

FEATURE_LABELS = {
    "summarization": "Summarization", "chat": "Document chat", "search": "Search", "extraction": "Entity extraction", "keywords": "Keywords",
    "action_items": "Action items", "classification": "Classification", "comparison": "Comparison", "translation": "Translation", "report": "Reports",
}


def _count(db: Session, stmt) -> int:
    return db.scalar(stmt) or 0


@router.get("/overview")
def overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    uid = user.id
    return {
        "total_documents": _count(db, select(func.count()).select_from(Document).where(Document.user_id == uid)),
        "processed_documents": _count(db, select(func.count()).select_from(Document).where(Document.user_id == uid, Document.status == "processed")),
        "total_summaries": _count(db, select(func.count()).select_from(Summary).where(Summary.user_id == uid)),
        "total_questions": _count(db, select(func.count()).select_from(ChatMessage).join(ChatSession).where(ChatSession.user_id == uid, ChatMessage.role == "user")),
        "total_comparisons": _count(db, select(func.count()).select_from(DocumentComparison).where(DocumentComparison.user_id == uid)),
        "total_entities": _count(db, select(func.count()).select_from(ExtractedEntity).where(ExtractedEntity.user_id == uid)),
    }


@router.get("/analytics")
def analytics(days: int = 30, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    uid = user.id
    days = max(7, min(days, 365))
    since = utcnow().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    created = db.scalars(select(Document.created_at).where(Document.user_id == uid, Document.created_at >= since)).all()
    per_day = Counter(c.date().isoformat() for c in created)
    timeline = [{"date": (since + timedelta(days=i)).date().isoformat(), "uploads": per_day.get((since + timedelta(days=i)).date().isoformat(), 0)} for i in range(days)]

    def grouped(col, where=()):
        rows = db.execute(select(col, func.count()).where(*where).group_by(col).order_by(func.count().desc())).all()
        return [{"name": r[0] or "unknown", "value": r[1]} for r in rows]

    usage = db.execute(select(ProcessingHistory.stage, func.count()).where(ProcessingHistory.user_id == uid, ProcessingHistory.stage.in_(list(FEATURE_LABELS))).group_by(ProcessingHistory.stage)).all()
    stage_stats = db.execute(
        select(ProcessingHistory.stage, func.avg(ProcessingHistory.duration_ms), func.count()).where(ProcessingHistory.user_id == uid, ProcessingHistory.status == "completed", ProcessingHistory.stage.in_(["text_extraction", "chunking", "embedding_indexing", "keyword_extraction", "entity_extraction", "classification"])).group_by(ProcessingHistory.stage)
    ).all()
    return {
        "uploads_over_time": timeline,
        "type_distribution": grouped(Document.file_type, (Document.user_id == uid,)),
        "category_distribution": grouped(DocumentCategory.category, (DocumentCategory.user_id == uid,)),
        "status_distribution": grouped(Document.status, (Document.user_id == uid,)),
        "feature_usage": sorted([{"name": FEATURE_LABELS[s], "value": n} for s, n in usage], key=lambda x: -x["value"]),
        "processing_stats": {
            "stage_avg_ms": [{"stage": s.replace("_", " "), "avg_ms": round(float(a or 0)), "runs": n} for s, a, n in stage_stats],
            "total_pages": _count(db, select(func.coalesce(func.sum(Document.page_count), 0)).where(Document.user_id == uid)),
            "total_words": _count(db, select(func.coalesce(func.sum(Document.word_count), 0)).where(Document.user_id == uid)),
            "total_chunks": _count(db, select(func.count()).select_from(DocumentChunk).where(DocumentChunk.user_id == uid)),
            "ocr_pages": _count(db, select(func.count()).select_from(DocumentPage).join(Document).where(Document.user_id == uid, DocumentPage.extraction_method == "ocr")),
            "total_storage_bytes": _count(db, select(func.coalesce(func.sum(Document.file_size), 0)).where(Document.user_id == uid)),
        },
        "recent_documents": [
            {"id": d.id, "filename": d.filename, "status": d.status, "file_type": d.file_type, "created_at": d.created_at}
            for d in db.scalars(select(Document).where(Document.user_id == uid).order_by(Document.created_at.desc()).limit(5))
        ],
    }
