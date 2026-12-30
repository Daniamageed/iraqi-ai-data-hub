from collections import Counter, defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DatasetRecord
from .text import ARABIC, normalize

FIELDS = {"word": 0.35, "meaning": 0.35, "example": 0.2, "category": 0.1}


def check(data: dict) -> tuple[str, list[str]]:
    """Status of one record on its own: valid, needs_review or invalid."""
    word = (data.get("word") or "").strip()
    meaning = (data.get("meaning") or "").strip()
    if not word:
        return "invalid", ["Empty record: no word"]
    if len(word) > 200:
        return "invalid", ["Word is longer than 200 characters"]
    if "\ufffd" in word + meaning:
        return "invalid", ["Text contains unreadable characters"]
    issues = []
    if not meaning:
        issues.append("Missing meaning")
    elif normalize(word) == normalize(meaning):
        issues.append("Meaning repeats the word")
    if not ARABIC.search(word):
        issues.append("Word has no Arabic letters")
    if len(word.split()) > 6:
        issues.append("Headword is unusually long for a word or expression")
    return ("needs_review" if issues else "valid"), issues


def as_dict(r: DatasetRecord) -> dict:
    return {"word": r.word, "meaning": r.meaning, "example": r.example,
            "category": r.category.name if r.category else None, "dialect": r.dialect}


def analyze(db: Session) -> dict:
    records = db.scalars(select(DatasetRecord)).unique().all()
    total = len(records)
    keys = Counter((r.word_norm, r.meaning_norm) for r in records)
    meanings = defaultdict(set)
    statuses, missing, flagged = Counter(), Counter(), []
    completeness = 0.0
    for r in records:
        data = as_dict(r)
        status, issues = check(data)
        if status != "invalid" and keys[(r.word_norm, r.meaning_norm)] > 1:
            status, issues = "duplicate", issues + ["Same word and meaning as another record"]
        statuses[status] += 1
        meanings[r.word_norm].add(r.meaning_norm)
        for field, weight in FIELDS.items():
            if data.get(field):
                completeness += weight
            else:
                missing[field] += 1
        if status != "valid":
            flagged.append({"id": r.id, "word": r.word, "status": status, "issues": issues})
    completeness = completeness / total if total else 0
    valid_share = statuses["valid"] / total if total else 0
    return {
        "total": total,
        "statuses": {s: statuses[s] for s in ("valid", "needs_review", "duplicate", "invalid")},
        "missing": {f: missing[f] for f in FIELDS},
        "multiple_meanings": sum(1 for m in meanings.values() if len(m) > 1),
        "completeness": round(completeness * 100, 1),
        "score": round((0.7 * completeness + 0.3 * valid_share) * 100, 1),
        "flagged": flagged,
    }
