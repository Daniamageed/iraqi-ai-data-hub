from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Category, DatasetRecord
from ..schemas import RecordData, RecordOut
from .text import normalize


def category_id(db: Session, name: str | None) -> str | None:
    if not name:
        return None
    found = db.scalar(select(Category).where(Category.name == name))
    if not found:
        found = Category(name=name)
        db.add(found)
        db.flush()
    return found.id


def find_duplicate(db: Session, data: RecordData, exclude: str | None = None) -> DatasetRecord | None:
    query = select(DatasetRecord).where(
        DatasetRecord.word_norm == normalize(data.word), DatasetRecord.meaning_norm == normalize(data.meaning)
    )
    if exclude:
        query = query.where(DatasetRecord.id != exclude)
    return db.scalars(query.limit(1)).first()


def apply(db: Session, record: DatasetRecord, data: RecordData) -> DatasetRecord:
    for field in ("word", "meaning", "dialect", "example", "source"):
        setattr(record, field, getattr(data, field))
    record.category_id = category_id(db, data.category)
    record.word_norm = normalize(data.word)
    record.meaning_norm = normalize(data.meaning)
    return record


def to_out(record: DatasetRecord) -> RecordOut:
    return RecordOut(
        id=record.id, word=record.word, meaning=record.meaning, dialect=record.dialect,
        category=record.category.name if record.category else None, example=record.example,
        source=record.source, created_at=record.created_at, updated_at=record.updated_at,
    )
