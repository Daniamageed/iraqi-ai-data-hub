import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..config import get_settings
from ..db import get_db
from ..models import AudioFile, Transcription
from ..schemas import TranscriptionData
from ..services import audio as audio_service
from ..services.exporter import serialize

router = APIRouter(tags=["media"])


def _audio_out(a: AudioFile) -> dict:
    return {"id": a.id, "title": a.title, "format": a.format, "size_bytes": a.size_bytes,
            "duration_seconds": a.duration_seconds, "collection": a.collection, "created_at": a.created_at,
            "transcriptions": [{"id": t.id, "title": t.title, "kind": t.kind, "status": t.status}
                               for t in a.transcriptions]}


@router.get("/audio")
def list_audio(q: str | None = None, format: str | None = None, collection: str | None = None,
               linked: bool | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200),
               db: Session = Depends(get_db)):
    query = select(AudioFile)
    if q:
        query = query.where(AudioFile.title.icontains(q, autoescape=True))
    if format:
        query = query.where(AudioFile.format == format)
    if collection:
        query = query.where(AudioFile.collection == collection)
    if linked is not None:
        has = AudioFile.transcriptions.any()
        query = query.where(has if linked else ~has)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    items = db.scalars(query.options(selectinload(AudioFile.transcriptions)).order_by(AudioFile.title)
                       .offset((page - 1) * page_size).limit(page_size)).all()
    return {"total": total, "items": [_audio_out(a) for a in items],
            "collections": list(db.scalars(select(AudioFile.collection).distinct()
                                           .where(AudioFile.collection.is_not(None))))}


@router.post("/audio", status_code=201)
def upload_audio(file: UploadFile, db: Session = Depends(get_db)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in audio_service.FORMATS:
        raise HTTPException(415, "Only WAV, MP3 and M4A files are accepted")
    head = file.file.read(16)
    if not audio_service.sniff(head, suffix):
        raise HTTPException(415, "The file content is not valid audio of that type")
    folder = get_settings().storage_dir / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex + suffix
    size, limit = len(head), get_settings().max_upload_mb * 1024 * 1024
    with (folder / name).open("wb") as out:
        out.write(head)
        while chunk := file.file.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                out.close()
                (folder / name).unlink()
                raise HTTPException(413, f"File is larger than {get_settings().max_upload_mb} MB")
            out.write(chunk)
    item = AudioFile(title=Path(file.filename).stem[:300], root="uploads", path=name, format=suffix[1:],
                     size_bytes=size, duration_seconds=audio_service.duration(folder / name),
                     collection="Uploads")
    db.add(item)
    db.commit()
    return _audio_out(item)


@router.get("/audio/{audio_id}/file")
def audio_file(audio_id: str, download: bool = False, db: Session = Depends(get_db)):
    item = db.get(AudioFile, audio_id)
    path = item and audio_service.resolve(item)
    if not path:
        raise HTTPException(404, "Recording not found")
    return FileResponse(path, media_type=audio_service.FORMATS["." + item.format],
                        filename=f"{item.title}.{item.format}",
                        content_disposition_type="attachment" if download else "inline",
                        headers={"Cache-Control": "private, no-store"})


def _transcript_out(t: Transcription, full: bool = False) -> dict:
    data = {"id": t.id, "title": t.title, "kind": t.kind, "status": t.status, "source": t.source,
            "audio_id": t.audio_id, "audio_title": t.audio.title if t.audio else None,
            "preview": t.text[:220], "updated_at": t.updated_at}
    if full:
        data.update(text=t.text, segments=t.segments)
    return data


def _transcripts(q, status, kind):
    query = select(Transcription)
    if q:
        query = query.where(or_(Transcription.text.icontains(q, autoescape=True),
                                Transcription.title.icontains(q, autoescape=True)))
    if status:
        query = query.where(Transcription.status == status)
    if kind:
        query = query.where(Transcription.kind == kind)
    return query


@router.get("/transcriptions")
def list_transcriptions(q: str | None = None, status: str | None = None, kind: str | None = None,
                        page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200),
                        db: Session = Depends(get_db)):
    query = _transcripts(q, status, kind)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    items = db.scalars(query.options(selectinload(Transcription.audio)).order_by(Transcription.title)
                       .offset((page - 1) * page_size).limit(page_size)).all()
    return {"total": total, "items": [_transcript_out(t) for t in items]}


@router.get("/transcriptions/export")
def export_transcriptions(format: Literal["json", "jsonl", "txt"] = "jsonl", q: str | None = None,
                          status: str | None = None, kind: str | None = None, db: Session = Depends(get_db)):
    items = db.scalars(_transcripts(q, status, kind).order_by(Transcription.title)).all()
    if format == "txt":
        body = "\n\n".join(f"# {t.title} [{t.kind}, {t.status}]\n{t.text}" for t in items)
    else:
        body = serialize([{"id": t.id, "title": t.title, "kind": t.kind, "status": t.status,
                           "audio_id": t.audio_id, "source": t.source, "text": t.text,
                           "segments": t.segments} for t in items], format)
    return Response(body, media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="transcriptions.{format}"'})


def _transcript(db, transcript_id) -> Transcription:
    item = db.get(Transcription, transcript_id)
    if not item:
        raise HTTPException(404, "Transcription not found")
    return item


@router.get("/transcriptions/{transcript_id}")
def get_transcription(transcript_id: str, db: Session = Depends(get_db)):
    return _transcript_out(_transcript(db, transcript_id), full=True)


@router.patch("/transcriptions/{transcript_id}")
def update_transcription(transcript_id: str, data: TranscriptionData, db: Session = Depends(get_db)):
    item = _transcript(db, transcript_id)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("audio_id") and not db.get(AudioFile, changes["audio_id"]):
        raise HTTPException(404, "Recording not found")
    for key, value in changes.items():
        if key == "audio_id" or value is not None:
            # Edited text replaces the timed segments; the imported original is kept.
            if key == "text" and value != item.text:
                item.segments = []
            setattr(item, key, value)
    db.commit()
    db.refresh(item)
    return _transcript_out(item, full=True)


@router.post("/audio/{audio_id}/transcription", status_code=201)
def create_transcription(audio_id: str, data: TranscriptionData, db: Session = Depends(get_db)):
    """Manual transcription. A speech-to-text engine would create drafts through the same path."""
    item = db.get(AudioFile, audio_id)
    if not item:
        raise HTTPException(404, "Recording not found")
    if not data.text:
        raise HTTPException(422, "Text is required")
    transcript = Transcription(audio_id=item.id, title=data.title or item.title, text=data.text,
                               status="draft", source="manual entry")
    db.add(transcript)
    db.commit()
    db.refresh(transcript)
    return _transcript_out(transcript, full=True)
