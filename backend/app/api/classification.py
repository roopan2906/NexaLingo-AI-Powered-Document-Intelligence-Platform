from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import DocumentCategory, User
from app.repositories.documents import get_owned_document, log_usage
from app.schemas.requests import ClassifyRequest
from app.services import classifier
from app.services.keyword_extractor import extract_keywords
from app.utils.text import split_sentences

router = APIRouter(prefix="/api/classification", tags=["Document Classification"])


@router.post("/predict")
def predict(body: ClassifyRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = get_owned_document(db, user.id, body.document_id)
    if doc.status != "processed":
        raise HTTPException(status.HTTP_409_CONFLICT, "The document has not finished processing yet.")
    text = "\n\n".join(p.text for p in doc.pages)
    cat = db.scalar(select(DocumentCategory).where(DocumentCategory.document_id == doc.id))
    if cat is None or body.refresh:
        res = classifier.classify(text)
        if cat is None:
            cat = DocumentCategory(document_id=doc.id, user_id=user.id)
            db.add(cat)
        cat.category, cat.confidence, cat.uncertain, cat.candidates, cat.method = res["category"], res["confidence"], res["uncertain"], res["candidates"], res["method"]
        db.commit()
        note = res.get("note")
    else:
        note = "Keyword evidence was weak or ambiguous; no category was assigned." if cat.uncertain else None
    kws = extract_keywords([c.text for c in doc.chunks], 10)
    sents = [s for s in split_sentences(doc.pages[0].text if doc.pages else "") if len(s.split()) >= 6][:2]
    log_usage(db, user.id, "classification", doc.id)
    return {
        "document_id": doc.id, "category": cat.category, "confidence": cat.confidence, "uncertain": cat.uncertain, "candidates": cat.candidates,
        "method": cat.method, "note": note,
        "keywords": [k["term"] for k in kws["keywords"][:10]],
        "overview": {"pages": doc.page_count, "words": doc.word_count, "language": doc.language, "file_type": doc.file_type, "opening_text": " ".join(sents)},
    }
