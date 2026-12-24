from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import User
from app.repositories.documents import get_owned_document, log_usage
from app.schemas.requests import TranslateRequest
from app.services import translation_service as ts

router = APIRouter(prefix="/api/translation", tags=["Translation"])


@router.get("/languages")
def languages(user: User = Depends(get_current_user)):
    return ts.language_status()


@router.post("/detect")
def detect(body: dict, user: User = Depends(get_current_user)):
    return ts.detect_language(str(body.get("text", "")))


@router.post("/translate")
def translate(body: TranslateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    text, source, doc_id = body.text, body.source_language, None
    if body.document_id is not None:
        doc = get_owned_document(db, user.id, body.document_id)
        if doc.status != "processed":
            raise HTTPException(status.HTTP_409_CONFLICT, "The document has not finished processing yet.")
        text, source, doc_id = "\n\n".join(p.text for p in doc.pages), source or doc.language, doc.id
    try:
        result = ts.translate(text or "", source, body.target_language)
    except ts.UnsupportedLanguage as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    except ts.TranslationUnavailable as exc:
        log_usage(db, user.id, "translation", doc_id, "failed", message="model unavailable")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))
    log_usage(db, user.id, "translation", doc_id)
    return result
