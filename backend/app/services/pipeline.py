"""Document processing pipeline (runs as a FastAPI background task)."""
import logging
import time
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import database
from app.config import settings
from app.models import Document, DocumentCategory, DocumentChunk, DocumentPage, ExtractedEntity, ProcessingHistory
from app.services import classifier, document_extractor, rag_service, vector_store
from app.services.chunker import chunk_pages
from app.services.entity_extractor import extract_entities
from app.services.keyword_extractor import extract_keywords
from app.services.translation_service import detect_language
from app.utils.files import user_upload_dir
from app.utils.text import word_count
from app.utils.timeutils import utcnow

logger = logging.getLogger("nexalingo.pipeline")


def reset_derived_data(db: Session, doc: Document) -> None:
    for model in (DocumentPage, DocumentChunk, ExtractedEntity, DocumentCategory):
        db.execute(delete(model).where(model.document_id == doc.id))
    vector_store.delete(doc.user_id, doc.id)
    db.commit()


def process_document(document_id: int) -> None:
    """Extract -> chunk -> embed -> classify -> entities. Never raises; failures are stored on the document."""
    db = database.SessionLocal()
    try:
        doc = db.get(Document, document_id)
        if doc is None:
            return
        _run(db, doc)
    except Exception:  # noqa: BLE001
        logger.exception("Unexpected pipeline failure for document %s", document_id)
    finally:
        db.close()


def _stage(db: Session, doc: Document, stage: str, fn, *args):
    start = time.perf_counter()
    try:
        result = fn(*args)
    except Exception as exc:
        db.rollback()
        db.add(ProcessingHistory(user_id=doc.user_id, document_id=doc.id, stage=stage, status="failed", duration_ms=int((time.perf_counter() - start) * 1000), message=str(exc)[:500]))
        db.commit()
        raise
    db.add(ProcessingHistory(user_id=doc.user_id, document_id=doc.id, stage=stage, status="completed", duration_ms=int((time.perf_counter() - start) * 1000)))
    db.commit()
    return result


def _run(db: Session, doc: Document) -> None:
    doc.status, doc.error_message = "processing", None
    db.commit()
    reset_derived_data(db, doc)
    path: Path = user_upload_dir(doc.user_id) / doc.stored_name
    deadline = time.monotonic() + settings.processing_timeout_seconds
    try:
        result = _stage(db, doc, "text_extraction", document_extractor.extract_document, path, doc.file_type, deadline)
        if not any(p.text.strip() for p in result.pages):
            msg = "No readable text was found in this document."
            if result.warnings:
                msg += " " + result.warnings[0]
            raise document_extractor.ExtractionError(msg)

        for p in result.pages:
            db.add(DocumentPage(document_id=doc.id, page_number=p.page_number, text=p.text, extraction_method=p.method, ocr_confidence=p.ocr_confidence, estimated_pagination=p.estimated))
        full_text = result.full_text
        doc.page_count = result.page_count
        doc.word_count = word_count(full_text)
        doc.ocr_used = result.ocr_used
        doc.extraction_info = {**result.metadata, "warnings": result.warnings}
        db.commit()

        pages = [(p.page_number, p.text) for p in result.pages if p.text.strip()]
        chunks = _stage(db, doc, "chunking", chunk_pages, pages)
        rows = [DocumentChunk(document_id=doc.id, user_id=doc.user_id, chunk_index=c.chunk_index, page_number=c.page_number, section=c.section, text=c.text, char_count=len(c.text)) for c in chunks]
        db.add_all(rows)
        db.commit()

        info = _stage(db, doc, "embedding_indexing", rag_service.index_document, db, doc.user_id, doc.id)
        doc.extraction_info = {**doc.extraction_info, "embedding_engine": info.get("engine"), "chunks": info.get("chunks")}

        lang = detect_language(full_text)
        doc.language = lang["code"]
        doc.extraction_info = {**doc.extraction_info, "language_confidence": lang["confidence"]}

        kw = _stage(db, doc, "keyword_extraction", extract_keywords, [c.text for c in chunks])
        doc.keywords = [k["term"] for k in (kw["keyphrases"][:8] + kw["keywords"][:12])][:16]

        ents, engines = _stage(db, doc, "entity_extraction", extract_entities, pages, [t["term"] for t in kw["technical_terms"][:10]])
        for e in ents:
            db.add(ExtractedEntity(document_id=doc.id, user_id=doc.user_id, category=e["category"], text=e["text"][:500], occurrences=e["occurrences"], pages=e["pages"][:50], confidence=e["confidence"], method=e["method"], context=e["context"]))
        doc.extraction_info = {**doc.extraction_info, "ner_engine": engines["ner"]}

        cls = _stage(db, doc, "classification", classifier.classify, full_text)
        db.add(DocumentCategory(document_id=doc.id, user_id=doc.user_id, category=cls["category"], confidence=cls["confidence"], uncertain=cls["uncertain"], candidates=cls["candidates"], method=cls["method"]))

        doc.status, doc.processed_at = "processed", utcnow()
        db.commit()
    except document_extractor.ExtractionError as exc:
        _fail(db, doc, str(exc))
    except Exception:  # noqa: BLE001
        logger.exception("Processing failed for document %s", doc.id)
        _fail(db, doc, "Processing failed unexpectedly. Please try reprocessing the document.")


def _fail(db: Session, doc: Document, message: str) -> None:
    db.rollback()
    doc = db.get(Document, doc.id)
    if doc is not None:
        doc.status, doc.error_message = "failed", message[:500]
        db.commit()
