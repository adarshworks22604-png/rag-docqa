"""Chat endpoints.

POST /chat/stream answers with Server-Sent Events, in this order:

    event: meta     {"conversation_id": 7}
    event: cache    {"hit": false}
    event: sources  [{"n": 1, "filename": "...", "page_start": 3, ...}, ...]   <- empty on refusal
    event: token    {"text": "Refunds are ..."}                                <- the whole answer
    event: answer   {"answer": "...", "citations": [...], "is_grounded": true}
    event: done     {}
    event: error    {"message": "..."}                                         <- only if something failed
"""
import json
import logging
import re

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import SessionLocal, get_db
from ..deps import current_user
from ..models import Conversation, Document, Message, User
from ..schemas import ChatRequest, ConversationOut, GroundedAnswer, MessageOut
from ..services import cache
from ..services.embeddings import get_embedder
from ..services.grounding import refusal
from ..services.llm import friendly_error, generate_answer, rewrite_question
from ..services.prompts import NO_DOCUMENTS_MESSAGE
from ..services.retrieval import filter_relevant, retrieve

log = logging.getLogger("chat")
router = APIRouter(prefix="/chat", tags=["chat"])


def sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _history(db: Session, conversation_id: int) -> list[dict]:
    """Recent turns for the prompt. Old [1]-style citations are removed because the numbering
    restarts with every question and would confuse the model."""
    rows = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.id.desc())
        .limit(settings.history_messages)
    ).all()
    return [
        {"role": m.role, "content": re.sub(r"\s*\[\d+\]", "", m.content)} for m in reversed(rows)
    ]


@router.post("/stream")
def stream_chat(body: ChatRequest, user: User = Depends(current_user)):
    user_id = user.id

    # A plain generator: Starlette iterates it in a worker thread, so the blocking embedding,
    # database and LLM calls inside never freeze the event loop. It opens its own DB session
    # because request-scoped sessions may already be closed once streaming starts.
    def generate():
        answer_parts: list[str] = []
        sources: list[dict] = []
        saved = False
        try:
            with SessionLocal() as db:
                conversation = None
                if body.conversation_id:
                    conversation = db.scalar(
                        select(Conversation).where(
                            Conversation.id == body.conversation_id, Conversation.user_id == user_id
                        )
                    )
                if conversation is None:
                    conversation = Conversation(user_id=user_id, title=body.question.strip()[:80])
                    db.add(conversation)
                    db.commit()

                history = _history(db, conversation.id)
                db.add(Message(conversation_id=conversation.id, role="user", content=body.question))
                db.commit()
                yield sse("meta", {"conversation_id": conversation.id})

                try:
                    # 1) make follow-up questions standalone
                    query = rewrite_question(body.question, history)
                    log.info("search query: %s", query)

                    # 2) semantic cache, scoped to the documents this question can search
                    stmt = select(Document.id).where(Document.user_id == user_id, Document.status == "ready")
                    if body.document_ids:
                        stmt = stmt.where(Document.id.in_(body.document_ids))
                    key = cache.make_key(user_id, list(db.scalars(stmt)))
                    vector = get_embedder().embed_query(query)
                    cached = cache.lookup(key, query, vector)
                    yield sse("cache", {"hit": cached is not None})

                    if cached:
                        result = GroundedAnswer(**cached["result"])
                        sources = cached["sources"]
                    else:
                        # 3) retrieve and generate
                        hits = retrieve(db, user_id, query, document_ids=body.document_ids)
                        relevant = filter_relevant(hits)
                        if not hits:
                            result = refusal()
                            result.answer = NO_DOCUMENTS_MESSAGE
                        elif not relevant:
                            result = refusal()
                        else:
                            result = generate_answer(query, relevant, history)

                        if result.is_grounded:
                            sources = [hit.to_source(n) for n, hit in enumerate(relevant, start=1)]
                            # Only verified answers are cached, never refusals.
                            cache.store(key, query, vector, result.model_dump(), sources)
                    yield sse("sources", sources)
                    answer_parts.append(result.answer)
                    yield sse("token", {"text": result.answer})
                    yield sse("answer", result.model_dump())
                    yield sse("done", {})
                except Exception as exc:  # noqa: BLE001 - report any failure to the browser
                    log.exception("chat failed")
                    yield sse("error", {"message": friendly_error(exc)})
                finally:
                    # Also runs when the browser aborts mid-answer, so partial answers are kept.
                    if answer_parts and not saved:
                        db.add(
                            Message(
                                conversation_id=conversation.id,
                                role="assistant",
                                content="".join(answer_parts),
                                sources=sources,
                            )
                        )
                        db.commit()
                        saved = True
        except GeneratorExit:
            raise
        except Exception:  # noqa: BLE001
            log.exception("chat setup failed")
            yield sse("error", {"message": "Something went wrong. Check the server log."})

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = (
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.id.desc())
        .limit(50)
    )
    return list(db.scalars(stmt))


def _owned_conversation(db: Session, user: User, conversation_id: int) -> Conversation:
    conversation = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    if conversation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    return conversation


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def list_messages(conversation_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    conversation = _owned_conversation(db, user, conversation_id)
    stmt = select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id)
    return list(db.scalars(stmt))


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(_owned_conversation(db, user, conversation_id))
    db.commit()