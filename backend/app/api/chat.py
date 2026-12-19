import time

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.database import get_db
from app.models import ChatMessage, ChatSession, Document, User
from app.repositories.documents import get_owned_documents, log_usage
from app.schemas.requests import ChatAskRequest
from app.utils.timeutils import utcnow
from app.services import rag_service

router = APIRouter(prefix="/api/chat", tags=["Document Chat"])


def _msg(m: ChatMessage) -> dict:
    return {"id": m.id, "role": m.role, "content": m.content, "sources": m.sources, "grounded": m.grounded, "engine": m.engine, "created_at": m.created_at}


def _session(s: ChatSession, with_messages: bool = True) -> dict:
    out = {"id": s.id, "title": s.title, "document_ids": s.document_ids, "created_at": s.created_at, "updated_at": s.updated_at, "message_count": len(s.messages)}
    if with_messages:
        out["messages"] = [_msg(m) for m in s.messages]
    return out


def _owned_session(db: Session, user_id: int, session_id: int) -> ChatSession:
    s = db.scalar(select(ChatSession).options(selectinload(ChatSession.messages)).where(ChatSession.id == session_id, ChatSession.user_id == user_id))
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    return s


@router.post("/ask")
def ask(body: ChatAskRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    docs = get_owned_documents(db, user.id, body.document_ids)  # 404 for any id not owned; 409 if unprocessed
    doc_ids = [d.id for d in docs]
    if body.session_id:
        session = _owned_session(db, user.id, body.session_id)
        session.document_ids = doc_ids
    else:
        session = ChatSession(user_id=user.id, document_ids=doc_ids, title=body.question.strip()[:80])
        db.add(session)
        db.flush()
    history = [m.content for m in session.messages if m.role == "user"] if body.session_id else []
    user_msg = ChatMessage(session_id=session.id, role="user", content=body.question.strip())
    db.add(user_msg)
    db.commit()
    start = time.perf_counter()
    try:
        result = rag_service.answer_question(db, user.id, doc_ids, body.question, history)
    except Exception:  # noqa: BLE001
        db.rollback()
        log_usage(db, user.id, "chat", None, "failed")
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "The answer could not be generated. Please try again.")
    bot = ChatMessage(session_id=session.id, role="assistant", content=result["answer"], sources=result["sources"], grounded=result["grounded"], engine=result["engine"])
    db.add(bot)
    session.updated_at = utcnow()
    db.commit()
    log_usage(db, user.id, "chat", doc_ids[0] if len(doc_ids) == 1 else None, duration_ms=int((time.perf_counter() - start) * 1000))
    return {"session_id": session.id, "user_message": _msg(user_msg), "assistant_message": _msg(bot)}


@router.get("/suggestions")
def suggestions(user: User = Depends(get_current_user)):
    return {"questions": rag_service.SUGGESTED_QUESTIONS}


@router.get("/sessions")
def list_sessions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ChatSession).options(selectinload(ChatSession.messages)).where(ChatSession.user_id == user.id).order_by(ChatSession.updated_at.desc()))
    return [_session(s, with_messages=False) for s in rows]


@router.get("/sessions/{session_id}")
def get_session(session_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _session(_owned_session(db, user.id, session_id))


@router.get("/history/{document_id}")
def history(document_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Previous conversations that involved this document."""
    if db.scalar(select(Document.id).where(Document.id == document_id, Document.user_id == user.id)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    rows = db.scalars(select(ChatSession).options(selectinload(ChatSession.messages)).where(ChatSession.user_id == user.id).order_by(ChatSession.updated_at.desc()))
    return [_session(s) for s in rows if document_id in (s.document_ids or [])]


@router.delete("/session/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(_owned_session(db, user.id, session_id))
    db.commit()
