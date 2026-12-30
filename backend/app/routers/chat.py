from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import ChatMessage, ChatSession, DatasetRecord, PendingRecord, User, now
from ..schemas import ChatInput, Ids, RecordData
from ..security import access, require_admin
from ..services import llm, quality, transform
from ..services import records as records_service
from ..services.text import normalize
from .files import read_tabular

router = APIRouter(prefix="/chat", tags=["chatbot"], dependencies=[Depends(require_admin)])


def evaluate(db: Session, data: dict, source_text: str | None, seen: set) -> tuple[dict, str, list[str]]:
    """Schema validation, quality checks and duplicate detection for one candidate."""
    try:
        record = RecordData(**data)
    except ValueError as error:
        return data, "invalid", [f"Schema: {e['loc'][0]}: {e['msg']}" for e in error.errors()]
    clean = record.model_dump()
    status, issues = quality.check(clean)
    if source_text is not None and normalize(record.word) not in normalize(source_text):
        status, issues = "needs_review", issues + ["This word does not appear in your input"]
    key = (normalize(record.word), normalize(record.meaning))
    if records_service.find_duplicate(db, record):
        status, issues = "duplicate", issues + ["Already in the official dataset"]
    elif key in seen:
        status, issues = "duplicate", issues + ["Repeated in this input"]
    seen.add(key)
    return clean, status, issues


def _pending_out(p: PendingRecord) -> dict:
    return {"id": p.id, "data": p.data, "status": p.status, "issues": p.issues,
            "review_state": p.review_state, "record_id": p.record_id}


def _session(db: Session, session_id: str, user: User) -> ChatSession:
    session = db.get(ChatSession, session_id)
    if not session or session.user_id != user.id:
        raise HTTPException(404, "Chat not found")
    return session


def _message_out(db: Session, m: ChatMessage) -> dict:
    records = db.scalars(select(PendingRecord).where(PendingRecord.message_id == m.id)
                         .order_by(PendingRecord.position)).all()
    return {"id": m.id, "role": m.role, "content": m.content, "meta": m.meta, "created_at": m.created_at,
            "records": [_pending_out(p) for p in records]}


@router.get("/status")
def status():
    return llm.status()


@router.get("/sessions")
def sessions(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    items = db.scalars(select(ChatSession).where(ChatSession.user_id == user.id)
                       .order_by(ChatSession.updated_at.desc()).limit(100)).all()
    return [{"id": s.id, "title": s.title, "updated_at": s.updated_at} for s in items]


@router.post("/sessions", status_code=201)
def create_session(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    session = ChatSession(user_id=user.id)
    db.add(session)
    db.commit()
    return {"id": session.id, "title": session.title}


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: str, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    session = _session(db, session_id, user)
    for model in (PendingRecord, ChatMessage):
        db.execute(delete(model).where(model.session_id == session.id))
    db.delete(session)
    db.commit()


@router.get("/sessions/{session_id}")
def history(session_id: str, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    _session(db, session_id, user)
    items = db.scalars(select(ChatMessage).where(ChatMessage.session_id == session_id)
                       .order_by(ChatMessage.created_at, ChatMessage.role.desc())).all()
    return [_message_out(db, m) for m in items]


def _transform(db: Session, session: ChatSession, content: str, engine: str, filename: str | None):
    meta = {"file": filename} if filename else {}
    question = ChatMessage(session_id=session.id, role="user", content=content, meta=meta)
    db.add(question)
    if session.title == "New chat":
        session.title = (filename or content.strip().splitlines()[0])[:60]
    session.updated_at = now()
    db.commit()

    notes, errors, rows, used = [], [], [], "rules"
    wants_llm = engine == "llm" or (engine == "auto" and llm.status()["configured"])
    # Well-formed tables and JSON are parsed exactly; a model is only needed for free text.
    if engine == "auto" and wants_llm:
        structured = content.lstrip()[:1] in "[{" or transform._table(
            [x for x in content.splitlines() if x.strip()])
        wants_llm = not structured
    if wants_llm:
        try:
            rows, used = llm.extract(content), "llm"
        except llm.LLMError as error:
            errors.append(str(error))
            if engine == "auto":
                notes.append("Used the built-in parser instead.")
    if used != "llm" and (not wants_llm or engine == "auto"):
        rows, parse_errors = transform.parse(content)
        errors += parse_errors

    reply = ChatMessage(session_id=session.id, role="assistant", content="", meta={})
    db.add(reply)
    db.flush()
    seen: set = set()
    counts: dict[str, int] = {}
    for position, row in enumerate(rows[:5000]):
        data = {"dialect": "Iraqi Arabic", **row}
        if filename:
            data.setdefault("source", filename)
        data, state, issues = evaluate(db, data, content if used == "llm" else None, seen)
        counts[state] = counts.get(state, 0) + 1
        db.add(PendingRecord(message_id=reply.id, session_id=session.id, position=position, data=data,
                             original_data=data, status=state, issues=issues))
    summary = f"Extracted {len(rows)} record(s)" + (
        ": " + ", ".join(f"{n} {s.replace('_', ' ')}" for s, n in counts.items()) if counts else "")
    if rows:
        summary += ". Nothing is in the dataset until you approve it."
    elif not errors:
        summary += ". I could not find a word–meaning pair in that input."
    reply.content = " ".join([summary, *notes])
    reply.meta = {"engine": used, "errors": errors[:50], "model": llm.status()["model"] if used == "llm" else None}
    db.commit()
    return [_message_out(db, question), _message_out(db, reply)]


@router.post("/sessions/{session_id}/messages")
def send(session_id: str, body: ChatInput, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    return _transform(db, _session(db, session_id, user), body.content, body.engine, None)


@router.post("/sessions/{session_id}/files")
def send_file(session_id: str, file: UploadFile, engine: str = Form("auto"), db: Session = Depends(get_db),
              user: User = Depends(require_admin)):
    session = _session(db, session_id, user)
    content = read_tabular(file, {".txt", ".md", ".csv", ".json", ".jsonl", ".xlsx"})
    if len(content) > 100_000:
        raise HTTPException(413, "Chat files are limited to 100,000 characters; use Dataset → Import for bulk data")
    if engine not in ("auto", "llm", "rules"):
        raise HTTPException(422, "Unknown engine")
    return _transform(db, session, content, engine, file.filename)


def _pending(db: Session, pending_id: str, user: User) -> PendingRecord:
    item = db.get(PendingRecord, pending_id)
    if not item:
        raise HTTPException(404, "Record not found")
    _session(db, item.session_id, user)
    return item


@router.put("/pending/{pending_id}")
def edit(pending_id: str, data: dict, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    item = _pending(db, pending_id, user)
    if item.review_state == "approved":
        raise HTTPException(409, "Already saved; edit it in Dataset Management")
    item.data, item.status, item.issues = evaluate(db, data, None, set())
    item.review_state = "pending"
    db.commit()
    return _pending_out(item)


@router.post("/pending/reject")
def reject(body: Ids, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    for pending_id in body.ids:
        item = _pending(db, pending_id, user)
        if item.review_state == "pending":
            item.review_state = "rejected"
    db.commit()
    return {"ok": True}


@router.post("/pending/approve")
def approve(body: Ids, db: Session = Depends(get_db), user: User = Depends(access)):
    saved, skipped = [], []
    for pending_id in body.ids:
        item = _pending(db, pending_id, user)
        if item.review_state != "pending":
            continue
        try:
            data = RecordData(**item.data)
        except ValueError:
            skipped.append({"id": item.id, "reason": "Invalid record; correct it first"})
            continue
        if quality.check(data.model_dump())[0] == "invalid":
            skipped.append({"id": item.id, "reason": "Invalid record; correct it first"})
            continue
        # Checked again here: the dataset may have changed since extraction.
        if not body.allow_duplicates and records_service.find_duplicate(db, data):
            skipped.append({"id": item.id, "reason": "Duplicate of an existing record"})
            continue
        message = db.scalars(select(ChatMessage).where(
            ChatMessage.session_id == item.session_id, ChatMessage.role == "user",
            ChatMessage.created_at <= db.get(ChatMessage, item.message_id).created_at,
        ).order_by(ChatMessage.created_at.desc()).limit(1)).first()
        data.source = data.source or "AI data chatbot"
        provenance = [{"file": "chat", "message_id": message.id if message else None,
                       "submitted_input": message.content if message else None,
                       "extracted": item.original_data, "approved_by": user.username,
                       "at": now().isoformat()}]
        record = records_service.apply(db, DatasetRecord(provenance=provenance, created_by=user.id), data)
        db.add(record)
        db.flush()
        item.review_state, item.record_id = "approved", record.id
        saved.append(item.id)
    db.commit()
    return {"saved": saved, "skipped": skipped}
