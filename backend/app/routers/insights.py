from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import (AudioFile, Category, CorpusDocument, DatasetExport, DatasetRecord, Transcription, User,
                      ValidationReport, now)
from ..schemas import PrepRequest
from ..security import access
from ..services import exporter, llm, quality, search
from ..services import records as records_service
from ..services.text import arabic_tokens

router = APIRouter()


@router.get("/dashboard", tags=["dashboard"])
def dashboard(db: Session = Depends(get_db)):
    count = lambda model, *where: db.scalar(select(func.count(model.id)).where(*where)) or 0
    records = db.execute(select(DatasetRecord.word, DatasetRecord.meaning, DatasetRecord.example,
                                DatasetRecord.word_norm, DatasetRecord.dialect, DatasetRecord.source,
                                DatasetRecord.created_at)).all()
    tokens = sum(len(arabic_tokens(t)) for r in records for t in (r.word, r.meaning, r.example))
    report = quality.analyze(db)
    daily = Counter(r.created_at.date().isoformat() for r in records)
    growth, running = [], 0
    for day in sorted(daily):
        running += daily[day]
        growth.append({"date": day, "added": daily[day], "total": running})
    top = lambda counter: [{"name": k, "value": v} for k, v in counter.most_common(8)]
    categories = db.execute(
        select(func.coalesce(Category.name, "Uncategorised"), func.count(DatasetRecord.id))
        .select_from(DatasetRecord).outerjoin(Category, DatasetRecord.category_id == Category.id)
        .group_by(Category.name).order_by(func.count(DatasetRecord.id).desc()).limit(8)).all()
    recent = db.scalars(select(DatasetRecord).order_by(DatasetRecord.updated_at.desc()).limit(6)).unique().all()
    newest = db.scalars(select(DatasetRecord).order_by(DatasetRecord.created_at.desc()).limit(6)).unique().all()
    week_ago = now() - timedelta(days=7)
    return {
        "totals": {
            "records": len(records),
            "unique_words": len({r.word_norm for r in records}),
            "lexicon_tokens": tokens,
            "corpus_tokens": db.scalar(select(func.sum(CorpusDocument.word_count))) or 0,
            "documents": count(CorpusDocument),
            "audio": count(AudioFile),
            "audio_hours": round((db.scalar(select(func.sum(AudioFile.duration_seconds))) or 0) / 3600, 2),
            "transcriptions": count(Transcription, Transcription.kind == "transcript"),
            "notes": count(Transcription, Transcription.kind == "notes"),
            "categories": count(Category),
            "new_records_7d": count(DatasetRecord, DatasetRecord.created_at >= week_ago),
        },
        "quality": {k: report[k] for k in ("score", "completeness", "statuses", "missing")},
        "categories": [{"name": n, "value": v} for n, v in categories],
        "dialects": top(Counter(r.dialect or "Unspecified" for r in records)),
        "sources": top(Counter((r.source or "Unknown").split("/")[0] for r in records)),
        "growth": growth[-60:],
        "recent_activity": [{"id": r.id, "word": r.word, "at": r.updated_at,
                             "action": "edited" if r.updated_at - r.created_at > timedelta(seconds=2)
                             else "added"} for r in recent],
        "recent_records": [records_service.to_out(r) for r in newest],
    }


@router.get("/quality", tags=["quality"])
def quality_report(status: str | None = None, page: int = Query(1, ge=1),
                   page_size: int = Query(25, ge=1, le=200), db: Session = Depends(get_db)):
    report = quality.analyze(db)
    flagged = report.pop("flagged")
    if status:
        flagged = [f for f in flagged if f["status"] == status]
    report["flagged_total"] = len(flagged)
    report["flagged"] = flagged[(page - 1) * page_size: page * page_size]
    last = db.scalars(select(ValidationReport).where(ValidationReport.kind == "import")
                      .order_by(ValidationReport.created_at.desc()).limit(1)).first()
    report["import_report"] = last and {"created_at": last.created_at, "summary": last.summary,
                                        "issues": last.issues}
    return report


@router.post("/quality/reports", status_code=201, tags=["quality"])
def save_report(db: Session = Depends(get_db)):
    report = quality.analyze(db)
    flagged = report.pop("flagged")
    item = ValidationReport(kind="quality", summary=report, issues=flagged)
    db.add(item)
    db.commit()
    return {"id": item.id, "summary": report, "issues": flagged}


def _hits(db: Session, hits):
    found = {r.id: r for r in db.scalars(select(DatasetRecord).where(
        DatasetRecord.id.in_([i for i, _ in hits]))).unique()}
    return [{**records_service.to_out(found[i]).model_dump(), "score": s} for i, s in hits if i in found]


@router.get("/explore/search", tags=["explorer"])
def explore(q: str = Query(min_length=1, max_length=500), limit: int = Query(20, ge=1, le=100),
            db: Session = Depends(get_db)):
    mode, hits = search.search(db, q, limit)
    return {"mode": mode, "results": _hits(db, hits)}


@router.get("/explore/related/{record_id}", tags=["explorer"])
def related(record_id: str, db: Session = Depends(get_db)):
    record = db.get(DatasetRecord, record_id)
    if not record:
        raise HTTPException(404, "Record not found")
    mode, hits = search.related(db, record)
    return {"mode": mode, "results": _hits(db, hits)}


@router.get("/explore/corpus", tags=["explorer"])
def corpus(q: str = Query(min_length=2, max_length=200), db: Session = Depends(get_db)):
    items = db.scalars(select(CorpusDocument).where(CorpusDocument.text.icontains(q, autoescape=True))
                       .limit(15)).all()
    results = []
    for d in items:
        at = max(d.text.lower().find(q.lower()), 0)
        results.append({"id": d.id, "kind": d.kind, "title": d.title, "url": d.url,
                        "snippet": d.text[max(at - 100, 0): at + 160]})
    return {"results": results}


@router.post("/prep/preview", tags=["model preparation"])
def preview(body: PrepRequest, db: Session = Depends(get_db)):
    accepted, report = exporter.prepare(db, body)
    return {"report": report, "sample": accepted[:10]}


@router.post("/prep/export", tags=["model preparation"])
def export(body: PrepRequest, db: Session = Depends(get_db), user: User = Depends(access)):
    accepted, report = exporter.prepare(db, body)
    if not accepted:
        raise HTTPException(422, "No records pass these settings")
    db.add(DatasetExport(user_id=user.id, format=body.format, split=body.split, report=report))
    db.commit()
    return Response(exporter.bundle(accepted, report, body), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="prepared-dataset.zip"'})


@router.get("/prep/history", tags=["model preparation"])
def export_history(db: Session = Depends(get_db)):
    items = db.scalars(select(DatasetExport).order_by(DatasetExport.created_at.desc()).limit(20)).all()
    return [{"id": e.id, "created_at": e.created_at, "format": e.format, "report": e.report} for e in items]


@router.get("/settings", tags=["settings"])
def settings():
    """Reports what is configured. Keys themselves are never returned."""
    s = get_settings()
    return {"llm": llm.status(), "search": search.status(), "embedding_model": s.embedding_model,
            "database": "PostgreSQL" if s.db_url.startswith("postgresql") else "SQLite",
            "max_upload_mb": s.max_upload_mb}
