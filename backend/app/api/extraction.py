import csv
import io
import json
import time

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import Document, ExtractedEntity, User
from app.repositories.documents import get_owned_document, log_usage, page_tuples
from app.schemas.requests import DocumentIdRequest, EntityRequest, KeywordRequest
from app.services import action_items, keyword_extractor
from app.services.entity_extractor import extract_entities
from app.utils.files import safe_download_name

router = APIRouter(prefix="/api/extraction", tags=["Information Extraction"])
DISCLAIMER = "Entities are detected automatically and may be incomplete or wrong. Regex-based items (emails, dates, amounts) are the most reliable; names, organisations and places carry a confidence score and detection method."


def _processed(db: Session, user: User, document_id: int) -> Document:
    doc = get_owned_document(db, user.id, document_id)
    if doc.status != "processed":
        raise HTTPException(status.HTTP_409_CONFLICT, "The document has not finished processing yet.")
    return doc


def _entity_list(db: Session, doc: Document) -> list[dict]:
    rows = db.scalars(select(ExtractedEntity).where(ExtractedEntity.document_id == doc.id).order_by(ExtractedEntity.category, ExtractedEntity.occurrences.desc(), ExtractedEntity.text))
    return [{"category": r.category, "text": r.text, "occurrences": r.occurrences, "pages": r.pages, "confidence": r.confidence, "method": r.method, "context": r.context} for r in rows]


@router.post("/entities")
def entities(body: EntityRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = _processed(db, user, body.document_id)
    start = time.perf_counter()
    if body.refresh:
        db.execute(delete(ExtractedEntity).where(ExtractedEntity.document_id == doc.id))
        ents, engines = extract_entities(page_tuples(doc))
        for e in ents:
            db.add(ExtractedEntity(document_id=doc.id, user_id=user.id, category=e["category"], text=e["text"][:500], occurrences=e["occurrences"], pages=e["pages"][:50], confidence=e["confidence"], method=e["method"], context=e["context"]))
        doc.extraction_info = {**doc.extraction_info, "ner_engine": engines["ner"]}
        db.commit()
    items = _entity_list(db, doc)
    if body.categories:
        wanted = {c.upper() for c in body.categories}
        items = [i for i in items if i["category"] in wanted]
    counts: dict[str, int] = {}
    for i in items:
        counts[i["category"]] = counts.get(i["category"], 0) + 1
    log_usage(db, user.id, "extraction", doc.id, duration_ms=int((time.perf_counter() - start) * 1000))
    return {"document_id": doc.id, "total": len(items), "counts": counts, "entities": items, "ner_engine": (doc.extraction_info or {}).get("ner_engine"), "disclaimer": DISCLAIMER}


@router.get("/{document_id}/export")
def export_entities(document_id: int, format: str = Query("csv", pattern="^(csv|json)$"), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = _processed(db, user, document_id)
    items = _entity_list(db, doc)
    base = safe_download_name(doc.filename.rsplit(".", 1)[0]) + "_entities"
    if format == "json":
        payload = json.dumps({"document": doc.filename, "disclaimer": DISCLAIMER, "entities": items}, indent=2, default=str)
        return Response(payload, media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{base}.json"'})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["category", "text", "occurrences", "pages", "confidence", "method", "context"])
    for i in items:
        w.writerow([i["category"], _csv_safe(i["text"]), i["occurrences"], ";".join(map(str, i["pages"])), i["confidence"], i["method"], _csv_safe(i["context"] or "")])
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{base}.csv"'})


def _csv_safe(v: str) -> str:
    """Neutralise spreadsheet formula injection."""
    return "'" + v if v[:1] in ("=", "+", "-", "@") else v


@router.post("/keywords")
def keywords(body: KeywordRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = _processed(db, user, body.document_id)
    from app.models import DocumentChunk

    texts = [c.text for c in db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc.id).order_by(DocumentChunk.chunk_index))]
    result = keyword_extractor.extract_keywords(texts, body.top_n)
    log_usage(db, user.id, "keywords", doc.id)
    return {"document_id": doc.id, **result, "method": "TF-IDF over document chunks (1-3 grams), NMF topic model, regex for technical terms"}


@router.post("/action-items")
def actions(body: DocumentIdRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = _processed(db, user, body.document_id)
    pages = page_tuples(doc)
    items = action_items.extract_action_items(pages)
    dates = action_items.extract_dates(pages)
    log_usage(db, user.id, "action_items", doc.id)
    return {
        "document_id": doc.id, "items": items, "important_dates": dates,
        "note": "Items are sentences matched by rules (e.g. 'will', 'must', 'by <date>'). 'extracted' means every field comes from the sentence itself; 'inferred' marks a field taken from a neighbouring sentence. Unstated owners/deadlines are left empty.",
    }
