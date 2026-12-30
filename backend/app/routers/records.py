from datetime import timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Category, DatasetRecord, User, now
from ..schemas import RecordData
from ..security import access
from ..services import records as service
from ..services import transform
from ..services.exporter import filtered, row, serialize
from .files import read_tabular

router = APIRouter(tags=["dataset"])
SORTS = {"word": DatasetRecord.word_norm, "created_at": DatasetRecord.created_at,
         "updated_at": DatasetRecord.updated_at, "meaning": DatasetRecord.meaning_norm}


def _get(db: Session, record_id: str) -> DatasetRecord:
    record = db.get(DatasetRecord, record_id)
    if not record:
        raise HTTPException(404, "Record not found")
    return record


@router.get("/records")
def list_records(q: str | None = None, category: str | None = None, dialect: str | None = None,
                 sort: Literal["word", "created_at", "updated_at", "meaning"] = "created_at",
                 order: Literal["asc", "desc"] = "desc", page: int = Query(1, ge=1),
                 page_size: int = Query(20, ge=1, le=200), db: Session = Depends(get_db)):
    query = filtered(q, category, dialect)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    column = SORTS[sort].asc() if order == "asc" else SORTS[sort].desc()
    items = db.scalars(query.order_by(column, DatasetRecord.id).offset((page - 1) * page_size)
                       .limit(page_size)).unique().all()
    return {"total": total, "page": page, "page_size": page_size, "items": [service.to_out(r) for r in items]}


@router.get("/records/export")
def export_records(format: Literal["json", "jsonl", "csv"] = "json", q: str | None = None,
                   category: str | None = None, dialect: str | None = None, db: Session = Depends(get_db)):
    items = db.scalars(filtered(q, category, dialect).order_by(DatasetRecord.word_norm)).unique().all()
    media = {"json": "application/json", "jsonl": "application/x-ndjson", "csv": "text/csv"}[format]
    body = serialize([row(r) for r in items], format)
    if format == "csv":
        body = "\ufeff" + body  # so Excel reads Arabic correctly
    return Response(body, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="dataset.{format}"'})


@router.post("/records/import")
def import_records(file: UploadFile, db: Session = Depends(get_db), user: User = Depends(access)):
    text = read_tabular(file, {".csv", ".json", ".jsonl", ".xlsx"})
    rows, errors = transform.parse(text)
    added = duplicates = 0
    for i, item in enumerate(rows, 1):
        try:
            data = RecordData(**{**item, "source": item.get("source") or file.filename})
        except ValueError as error:
            errors.append(f"Record {i}: {str(error)[:200]}")
            continue
        if service.find_duplicate(db, data):
            duplicates += 1
            continue
        provenance = [{"file": file.filename, "location": str(i), "original": item,
                       "imported_at": now().astimezone(timezone.utc).isoformat()}]
        db.add(service.apply(db, DatasetRecord(provenance=provenance, created_by=user.id), data))
        db.flush()
        added += 1
    db.commit()
    return {"added": added, "duplicates_skipped": duplicates, "errors": errors[:100], "error_count": len(errors)}


@router.get("/records/{record_id}")
def get_record(record_id: str, db: Session = Depends(get_db)):
    record = _get(db, record_id)
    return {**service.to_out(record).model_dump(), "provenance": record.provenance}


@router.post("/records", status_code=201)
def create_record(data: RecordData, allow_duplicate: bool = False, db: Session = Depends(get_db),
                  user: User = Depends(access)):
    if not allow_duplicate and service.find_duplicate(db, data):
        raise HTTPException(409, "A record with this word and meaning already exists")
    record = service.apply(db, DatasetRecord(provenance=[{"file": "manual entry"}], created_by=user.id), data)
    db.add(record)
    db.commit()
    db.refresh(record)
    return service.to_out(record)


@router.put("/records/{record_id}")
def update_record(record_id: str, data: RecordData, db: Session = Depends(get_db),
                  user: User = Depends(access)):
    record = _get(db, record_id)
    before = {k: v for k, v in row(record).items() if k not in ("id", "created_at")}
    record.provenance = record.provenance + [{"edited_by": user.username, "at": now().isoformat(),
                                              "previous": before}]
    service.apply(db, record, data)
    db.commit()
    db.refresh(record)
    return service.to_out(record)


@router.delete("/records/{record_id}", status_code=204)
def delete_record(record_id: str, db: Session = Depends(get_db)):
    db.delete(_get(db, record_id))
    db.commit()


@router.get("/facets")
def facets(db: Session = Depends(get_db)):
    return {
        "categories": list(db.scalars(select(Category.name).order_by(Category.name))),
        "dialects": list(db.scalars(select(DatasetRecord.dialect).where(DatasetRecord.dialect.is_not(None))
                                    .distinct().order_by(DatasetRecord.dialect))),
    }
