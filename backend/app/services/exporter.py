import io
import json
import random
import zipfile
from collections import Counter

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..models import Category, DatasetRecord, now
from ..schemas import PrepRequest
from . import quality
from .text import clean, normalize
from .transform import to_csv, to_jsonl


def serialize(rows: list[dict], fmt: str) -> str:
    if fmt == "json":
        return json.dumps(rows, ensure_ascii=False, indent=2)
    return to_jsonl(rows) if fmt == "jsonl" else to_csv(rows)


def row(r: DatasetRecord) -> dict:
    return {"id": r.id, "word": r.word, "meaning": r.meaning, "dialect": r.dialect,
            "category": r.category.name if r.category else None, "example": r.example,
            "source": r.source, "created_at": r.created_at.isoformat()}


def filtered(q: str | None, category: str | None, dialect: str | None, ids: list[str] | None = None):
    query = select(DatasetRecord)
    if ids is not None:
        query = query.where(DatasetRecord.id.in_(ids))
    if q and (term := normalize(q)):
        like = "%" + term.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
        query = query.where(or_(DatasetRecord.word_norm.like(like, escape="\\"),
                                DatasetRecord.meaning_norm.like(like, escape="\\")))
    if category == "__none__":
        query = query.where(DatasetRecord.category_id.is_(None))
    elif category:
        query = query.join(Category, DatasetRecord.category_id == Category.id).where(Category.name == category)
    if dialect:
        query = query.where(DatasetRecord.dialect == dialect)
    return query


def split(rows: list[dict], ratios, seed: int) -> dict[str, list[dict]]:
    """All records of one headword land in the same split, so test words are never seen in training."""
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(normalize(r["word"]), []).append(r)
    keys = sorted(groups)
    random.Random(seed).shuffle(keys)
    total, placed = len(rows), 0
    result = {"train": [], "validation": [], "test": []}
    for key in keys:
        name = "train" if placed < total * ratios[0] else (
            "validation" if placed < total * (ratios[0] + ratios[1]) else "test")
        if ratios[("train", "validation", "test").index(name)] == 0:
            name = "train"
        result[name] += groups[key]
        placed += len(groups[key])
    return result


def prepare(db: Session, request: PrepRequest) -> tuple[list[dict], dict]:
    query = filtered(request.q, request.category, request.dialect, request.ids)
    records = db.scalars(query.order_by(DatasetRecord.word_norm, DatasetRecord.id)).unique().all()
    accepted, seen, reasons, missing = [], set(), Counter(), Counter()
    duplicates = 0
    for record in records:
        item = row(record)
        if request.clean:
            for field in ("word", "meaning", "example"):
                item[field] = clean(item[field])
        for field in ("meaning", "example", "category", "dialect"):
            if not item[field]:
                missing[field] += 1
        status, issues = quality.check(item)
        lacking = [f for f in request.require if not item[f]]
        if status == "invalid":
            reasons[issues[0]] += 1
            continue
        if lacking:
            reasons["Missing required " + ", ".join(lacking)] += 1
            continue
        key = (normalize(item["word"]), normalize(item["meaning"]))
        if key in seen:
            duplicates += 1
            if request.remove_duplicates:
                continue
        seen.add(key)
        accepted.append(item)
    report = {
        "export_date": now().isoformat(), "total_records": len(records), "accepted_records": len(accepted),
        "rejected_records": sum(reasons.values()), "rejection_reasons": dict(reasons),
        "duplicate_records": duplicates, "duplicates_removed": duplicates if request.remove_duplicates else 0,
        "missing_fields": dict(missing), "cleaned": request.clean, "format": request.format,
        "note": "Prepared data only. No model has been trained.",
    }
    if request.split:
        report.update(ratios=request.ratios, seed=request.seed,
                      split_sizes={k: len(v) for k, v in split(accepted, request.ratios, request.seed).items()})
    return accepted, report


def bundle(accepted: list[dict], report: dict, request: PrepRequest) -> bytes:
    buffer = io.BytesIO()
    parts = split(accepted, request.ratios, request.seed) if request.split else {"dataset": accepted}
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, rows in parts.items():
            archive.writestr(f"{name}.{request.format}", serialize(rows, request.format))
        archive.writestr("report.json", json.dumps(report, ensure_ascii=False, indent=2))
    return buffer.getvalue()
