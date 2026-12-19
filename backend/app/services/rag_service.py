"""Retrieval-Augmented Generation over a user's own documents.

Pipeline: question -> embedding -> vector search (restricted to document ids owned by the caller) ->
relevance gating -> answer generation grounded in the retrieved chunks -> sources with page numbers.

Answer engines
* ``transformers:<QA_MODEL>``  - instruction-tuned seq2seq (default FLAN-T5) answering only from context.
* ``extractive``               - best-matching sentences from the retrieved chunks (fallback).
If the evidence is too weak (or the model says it is unanswerable) the assistant replies that the
information could not be found instead of guessing.
"""
import logging
import re

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Document, DocumentChunk, ExtractedEntity
from app.services import model_registry, vector_store
from app.services.embedding_service import embedding_service
from app.utils.text import STOPWORDS, clean_excerpt, content_tokens, split_sentences

logger = logging.getLogger("nexalingo.rag")

NOT_FOUND = "I could not find that information in the selected document(s)."
SUGGESTED_QUESTIONS = [
    "What is the main objective of this document?",
    "What are the key findings?",
    "List the important dates.",
    "What challenges are mentioned?",
    "Summarize the conclusion.",
    "What is the total financial amount mentioned?",
]

_EXPAND = [
    (re.compile(r"\b(objective|purpose|aim|goal)s?\b", re.I), "objective purpose aim goal introduction abstract overview"),
    (re.compile(r"\b(method|methodology|approach)\b", re.I), "methodology method approach procedure steps"),
    (re.compile(r"\bfindings?\b|\bresults?\b", re.I), "findings results show found discovered"),
    (re.compile(r"\bchallenges?\b|\bproblems?\b|\bissues?\b|\brisks?\b|\blimitations?\b", re.I), "challenges problems issues risks limitations difficulties"),
    (re.compile(r"\bconclusion\b|\bconclude", re.I), "conclusion conclude recommend summary future work"),
]
_DATE_Q = re.compile(r"\b(dates?|deadlines?|timeline|schedule|when)\b", re.I)
_MONEY_Q = re.compile(r"\b(total|amounts?|cost|costs|price|budget|financial|revenue|money|how much|fees?|expenses?)\b", re.I)
_COMPARE_Q = re.compile(r"\b(compare|difference|differences|versus|vs\.?)\b", re.I)


class RAGError(RuntimeError):
    pass


# ----------------------------------------------------------------------------- indexing
def index_document(db: Session, user_id: int, document_id: int) -> dict:
    chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == document_id, DocumentChunk.user_id == user_id).order_by(DocumentChunk.chunk_index)).all()
    if not chunks:
        vector_store.delete(user_id, document_id)
        return {"chunks": 0, "engine": embedding_service.engine()}
    matrix, engine = embedding_service.embed([c.text for c in chunks])
    vector_store.save(user_id, document_id, [c.id for c in chunks], matrix, engine)
    return {"chunks": len(chunks), "engine": engine, "dim": int(matrix.shape[1])}


def ensure_indexed(db: Session, user_id: int, document_ids: list[int]) -> str:
    """Make sure every document has vectors built by the current embedding engine."""
    engine = embedding_service.engine()
    for doc_id in document_ids:
        item = vector_store.load(user_id, doc_id)
        if item is None or item[2] != engine:
            index_document(db, user_id, doc_id)
    return engine


# ----------------------------------------------------------------------------- retrieval
def retrieve(db: Session, user_id: int, document_ids: list[int], query: str, top_k: int | None = None, min_score: float | None = None) -> tuple[list[dict], str]:
    """Return ranked chunk dicts. ``document_ids`` must already be ownership-checked by the caller."""
    top_k = top_k or settings.rag_top_k
    engine = ensure_indexed(db, user_id, document_ids)
    qvec, _ = embedding_service.embed_query(query)
    hits = vector_store.search(user_id, document_ids, qvec, engine, top_k)
    threshold = embedding_service.relevance_threshold(engine) if min_score is None else min_score
    hits = [h for h in hits if h[2] >= threshold]
    if not hits:
        return [], engine
    rows = {c.id: c for c in db.scalars(select(DocumentChunk).where(DocumentChunk.id.in_([h[0] for h in hits]), DocumentChunk.user_id == user_id))}
    names = {d.id: d.filename for d in db.scalars(select(Document).where(Document.id.in_(document_ids), Document.user_id == user_id))}
    out = []
    for chunk_id, doc_id, score in hits:
        c = rows.get(chunk_id)
        if c is None or c.document_id not in names:
            continue
        out.append({
            "chunk_id": c.id, "document_id": c.document_id, "document_name": names[c.document_id], "page": c.page_number,
            "section": c.section, "text": c.text, "score": round(float(score), 4),
        })
    return out, engine


# ----------------------------------------------------------------------------- answering
def answer_question(db: Session, user_id: int, document_ids: list[int], question: str, history: list[str] | None = None) -> dict:
    q = question.strip()
    retrieval_query = _expand(q)
    if history and len(content_tokens(q)) < 2:  # short follow-up: borrow context from the previous question
        retrieval_query = f"{history[-1]} {retrieval_query}"

    if _COMPARE_Q.search(q) and len(document_ids) > 1:
        return _answer_compare(db, user_id, document_ids, retrieval_query, q)
    special = _structured_answer(db, user_id, document_ids, q)
    if special:
        return special

    hits, engine = retrieve(db, user_id, document_ids, retrieval_query)
    if not hits or not _has_evidence(q, hits, engine):
        return _not_found(engine)
    qa = model_registry.load_qa_generator()
    if qa is not None:
        text = _generate_answer(qa, q, hits)
        if text is None:
            return _not_found(f"transformers:{settings.qa_model}")
        return _result(text, hits, f"transformers:{settings.qa_model}")
    text = _extractive_answer(q, hits, engine)
    if not text:
        return _not_found(engine)
    return _result(text, hits, f"extractive ({engine})")


def _expand(q: str) -> str:
    extra = [e for rx, e in _EXPAND if rx.search(q)]
    return q + (" " + " ".join(extra) if extra else "")


def _has_evidence(q: str, hits: list[dict], engine: str) -> bool:
    qt = set(content_tokens(q))
    if not qt:
        return True
    text_tokens = set(content_tokens(" ".join(h["text"] for h in hits)))
    overlap = len(qt & text_tokens) / len(qt)
    semantic = engine.startswith("sentence-transformers")
    return overlap >= 0.3 or (semantic and hits[0]["score"] >= 0.5) or any(rx.search(q) for rx, _ in _EXPAND)


def _not_found(engine: str) -> dict:
    return {"answer": NOT_FOUND, "grounded": False, "sources": [], "engine": engine}


def _result(text: str, hits: list[dict], engine: str, grounded: bool = True) -> dict:
    sources = [
        {"document_id": h["document_id"], "document_name": h["document_name"], "page": h["page"], "section": h["section"],
         "excerpt": clean_excerpt(h["text"], 450), "score": h["score"]}
        for h in hits
    ]
    return {"answer": text, "grounded": grounded, "sources": sources, "engine": engine}


def _extractive_answer(q: str, hits: list[dict], engine: str, max_sentences: int = 3) -> str | None:
    qt = set(content_tokens(q))
    cands: list[tuple[float, int, int, str]] = []
    for hi, h in enumerate(hits):
        for si, s in enumerate(split_sentences(h["text"])):
            if len(s.split()) >= 4:
                cands.append((0.0, hi, si, s))
    if not cands:
        return None
    mat, _ = embedding_service.embed([c[3] for c in cands])
    qv, _ = embedding_service.embed_query(q)
    sims = mat @ qv
    scored = []
    for (_, hi, si, s), sim in zip(cands, sims):
        sect = set(content_tokens(hits[hi].get("section") or ""))
        overlap = len(qt & (set(content_tokens(s)) | sect)) / len(qt) if qt else 0
        scored.append((0.6 * float(sim) + 0.4 * overlap + 0.05 * (1 - hi / len(hits)), hi, si, s, overlap))
    scored.sort(reverse=True)
    best = [t for t in scored[:max_sentences] if t[0] > 0.12 and (t[4] > 0 or not qt or engine.startswith("sentence"))]
    if not best:
        return None
    ordered = sorted(best, key=lambda t: (hits[t[1]]["page"], t[1], t[2]))
    return " ".join(t[3] for t in ordered)


def _generate_answer(bundle, q: str, hits: list[dict]) -> str | None:
    import torch

    tok, model = bundle
    budget, parts = 900, []
    used = 0
    for i, h in enumerate(hits, 1):
        piece = f"[{i}] (page {h['page']}) {h['text']}"
        n = len(tok.encode(piece, add_special_tokens=False))
        if used + n > budget and parts:
            break
        parts.append(piece)
        used += n
    prompt = (
        "Answer the question using ONLY the context. If the context does not contain the answer, reply exactly: unanswerable.\n\n"
        "Context:\n" + "\n".join(parts) + f"\n\nQuestion: {q}\nAnswer:"
    )
    inputs = tok(prompt, return_tensors="pt", truncation=True, max_length=1024).to(model.device)
    with torch.no_grad():
        out = model.generate(**inputs, max_new_tokens=200, num_beams=3, no_repeat_ngram_size=3)
    text = tok.decode(out[0], skip_special_tokens=True).strip()
    if not text or "unanswerable" in text.lower():
        return None
    return text


# ----------------------------------------------------------------------------- structured / multi-doc answers
def _entity_rows(db: Session, user_id: int, document_ids: list[int], category: str) -> list[ExtractedEntity]:
    return list(db.scalars(select(ExtractedEntity).where(ExtractedEntity.user_id == user_id, ExtractedEntity.document_id.in_(document_ids), ExtractedEntity.category == category).order_by(ExtractedEntity.document_id, ExtractedEntity.id)))


_GENERIC = {"mention", "document", "list", "give", "tell", "show", "important", "total", "financial", "amount", "cost", "price", "budget", "money", "date", "deadline", "fee",
            "expense", "revenue", "timeline", "schedule", "much", "file", "text", "pdf", "report", "key", "main", "found", "name", "find", "display", "provide", "state"}


def _is_pure_lookup(q: str) -> bool:
    """True when the question is only about dates/amounts in general (not about a specific named thing)."""
    return len({t for t in content_tokens(q)} - {content_tokens(w)[0] for w in _GENERIC if content_tokens(w)}) <= 1


def _structured_answer(db: Session, user_id: int, document_ids: list[int], q: str) -> dict | None:
    names = {d.id: d.filename for d in db.scalars(select(Document).where(Document.id.in_(document_ids), Document.user_id == user_id))}
    lower = q.lower()
    if not _is_pure_lookup(q):
        return None
    if _DATE_Q.search(q) and re.search(r"\b(list|important|what|which|all)\b", lower) and ("date" in lower or "deadline" in lower):
        rows = _entity_rows(db, user_id, document_ids, "DATE")
        if not rows:
            return _not_found("entity-lookup")
        lines = [f"• {r.text}" + (f" (p. {', '.join(map(str, r.pages[:4]))})" if r.pages else "") for r in rows[:30]]
        sources = [{"document_id": r.document_id, "document_name": names.get(r.document_id, ""), "page": (r.pages or [None])[0], "section": None, "excerpt": r.context or r.text, "score": r.confidence} for r in rows[:8]]
        return {"answer": "Dates found in the document(s):\n" + "\n".join(lines), "grounded": True, "sources": sources, "engine": "entity-lookup (regex)"}
    if _MONEY_Q.search(q) and re.search(r"\b(total|amount|how much|financial|cost|budget|price)\b", lower) and not re.search(r"\b(why|explain|describe)\b", lower):
        rows = _entity_rows(db, user_id, document_ids, "MONEY")
        if not rows:
            return _not_found("entity-lookup")
        parsed = [(r, parse_money(r.text)) for r in rows]
        lines = [f"• {r.text}" + (f" (p. {', '.join(map(str, r.pages[:4]))})" if r.pages else "") for r, _ in parsed[:30]]
        ans = "Financial amounts mentioned:\n" + "\n".join(lines)
        currencies = {p[0] for _, p in parsed if p[1] is not None}
        values = [p[1] for _, p in parsed if p[1] is not None]
        if len(currencies) == 1 and len(values) >= 2:
            cur = next(iter(currencies))
            ans += f"\n\nIf these are separate line items, their arithmetic sum is {cur}{sum(values):,.2f}. This total is computed from the extracted amounts and is not stated in the document."
        sources = [{"document_id": r.document_id, "document_name": names.get(r.document_id, ""), "page": (r.pages or [None])[0], "section": None, "excerpt": r.context or r.text, "score": r.confidence} for r, _ in parsed[:8]]
        return {"answer": ans, "grounded": True, "sources": sources, "engine": "entity-lookup (regex)"}
    return None


_MULT = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "mn": 1e6, "billion": 1e9, "b": 1e9, "bn": 1e9, "crore": 1e7, "lakh": 1e5}
_SYMBOL = {"$": "$", "usd": "$", "dollars": "$", "€": "€", "eur": "€", "euros": "€", "£": "£", "gbp": "£", "pounds": "£", "₹": "₹", "inr": "₹", "rs": "₹", "rupees": "₹", "¥": "¥", "jpy": "¥"}


def parse_money(text: str) -> tuple[str, float | None]:
    t = text.lower().replace(",", "")
    cur = next((sym for key, sym in _SYMBOL.items() if re.search(rf"(?<![a-z]){re.escape(key)}(?![a-z])" if key.isalpha() else re.escape(key), t)), "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*([a-z]+)?", t)
    if not m:
        return cur, None
    val = float(m.group(1)) * _MULT.get((m.group(2) or ""), 1)
    return cur, val


def _answer_compare(db: Session, user_id: int, document_ids: list[int], query: str, q: str) -> dict:
    query = _COMPARE_Q.sub(" ", query)
    q = _COMPARE_Q.sub(" ", q)
    all_hits, engine = [], embedding_service.engine()
    per_doc = []
    for doc_id in document_ids[:4]:
        hits, engine = retrieve(db, user_id, [doc_id], query, top_k=3)
        if hits and _has_evidence(q, hits, engine):
            text = _extractive_answer(q, hits, engine, max_sentences=2)
            if text:
                per_doc.append(f"**{hits[0]['document_name']}** — {text}")
                all_hits.extend(hits)
    if not per_doc:
        return _not_found(engine)
    ans = "Relevant statements from each document (side by side, no inference added):\n\n" + "\n\n".join(per_doc)
    if len(per_doc) < min(len(document_ids), 4):
        ans += "\n\nNote: at least one selected document had no relevant passage for this question."
    return _result(ans, all_hits, f"extractive-compare ({engine})")
