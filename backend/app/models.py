import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from .db import Base


def new_id() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """SQLite drops time zones; everything stored is UTC, so restore it on the way out."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


class Timestamped:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, onupdate=now)


class User(Timestamped, Base):
    __tablename__ = "users"
    username: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="admin")  # admin | viewer


class Category(Timestamped, Base):
    __tablename__ = "categories"
    name: Mapped[str] = mapped_column(String(120), unique=True)


class DatasetRecord(Timestamped, Base):
    __tablename__ = "dataset_records"
    word: Mapped[str] = mapped_column(String(200))
    meaning: Mapped[str | None] = mapped_column(Text)
    dialect: Mapped[str | None] = mapped_column(String(80), index=True)
    category_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), index=True)
    example: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(300), index=True)
    provenance: Mapped[list] = mapped_column(JSON, default=list)
    word_norm: Mapped[str] = mapped_column(String(200), index=True)
    meaning_norm: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    category: Mapped[Category | None] = relationship(lazy="joined")


class AudioFile(Timestamped, Base):
    __tablename__ = "audio_files"
    title: Mapped[str] = mapped_column(String(300), index=True)
    root: Mapped[str] = mapped_column(String(10))  # dataset | uploads
    path: Mapped[str] = mapped_column(String(600))  # relative to the root
    format: Mapped[str] = mapped_column(String(8), index=True)
    size_bytes: Mapped[int] = mapped_column(Integer)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    collection: Mapped[str | None] = mapped_column(String(200), index=True)
    transcriptions: Mapped[list["Transcription"]] = relationship(back_populates="audio")
    __table_args__ = (Index("ux_audio_root_path", "root", "path", unique=True),)


class Transcription(Timestamped, Base):
    __tablename__ = "transcriptions"
    audio_id: Mapped[str | None] = mapped_column(ForeignKey("audio_files.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(12), default="transcript")  # transcript | notes
    text: Mapped[str] = mapped_column(Text)
    segments: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    source: Mapped[str | None] = mapped_column(String(600), index=True)
    original: Mapped[str | None] = mapped_column(Text)
    audio: Mapped[AudioFile | None] = relationship(back_populates="transcriptions")


class CorpusDocument(Timestamped, Base):
    __tablename__ = "corpus_documents"
    kind: Mapped[str] = mapped_column(String(12), index=True)  # article | qa
    title: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(600))
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True)
    word_count: Mapped[int] = mapped_column(Integer, default=0)


class ChatSession(Timestamped, Base):
    __tablename__ = "chat_sessions"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="New chat")


class ChatMessage(Timestamped, Base):
    __tablename__ = "chat_messages"
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(12))
    content: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class PendingRecord(Timestamped, Base):
    __tablename__ = "pending_records"
    message_id: Mapped[str] = mapped_column(ForeignKey("chat_messages.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    data: Mapped[dict] = mapped_column(JSON)
    original_data: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20))  # valid | needs_review | duplicate | invalid
    issues: Mapped[list] = mapped_column(JSON, default=list)
    review_state: Mapped[str] = mapped_column(String(12), default="pending", index=True)
    record_id: Mapped[str | None] = mapped_column(ForeignKey("dataset_records.id", ondelete="SET NULL"))


class ValidationReport(Timestamped, Base):
    __tablename__ = "validation_reports"
    kind: Mapped[str] = mapped_column(String(20), index=True)  # import | quality
    summary: Mapped[dict] = mapped_column(JSON)
    issues: Mapped[list] = mapped_column(JSON, default=list)


class DatasetExport(Timestamped, Base):
    __tablename__ = "dataset_exports"
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    format: Mapped[str] = mapped_column(String(8))
    split: Mapped[bool] = mapped_column(Boolean, default=False)
    report: Mapped[dict] = mapped_column(JSON)
