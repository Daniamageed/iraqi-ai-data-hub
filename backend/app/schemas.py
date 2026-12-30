from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RecordData(BaseModel):
    """The dataset record schema. Every field but `word` is optional."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    word: str = Field(min_length=1, max_length=200)
    meaning: str | None = Field(default=None, max_length=4000)
    dialect: str | None = Field(default=None, max_length=80)
    category: str | None = Field(default=None, max_length=120)
    example: str | None = Field(default=None, max_length=4000)
    source: str | None = Field(default=None, max_length=300)

    @field_validator("meaning", "dialect", "category", "example", "source", mode="after")
    @classmethod
    def blank_to_none(cls, value):
        return value or None


class RecordOut(BaseModel):
    id: str
    word: str
    meaning: str | None
    dialect: str | None
    category: str | None
    example: str | None
    source: str | None
    created_at: datetime
    updated_at: datetime


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=10, max_length=200)
    setup_token: str | None = None


class ChatInput(BaseModel):
    content: str = Field(min_length=1, max_length=100_000)
    engine: Literal["auto", "llm", "rules"] = "auto"


class Ids(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=5000)
    allow_duplicates: bool = False


class TranscriptionData(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    text: str | None = Field(default=None, min_length=1, max_length=500_000)
    status: Literal["draft", "in_review", "verified"] | None = None
    audio_id: str | None = None


class PrepRequest(BaseModel):
    ids: list[str] | None = None
    q: str | None = None
    category: str | None = None
    dialect: str | None = None
    require: list[Literal["meaning", "example", "category", "dialect"]] = ["meaning"]
    clean: bool = True
    remove_duplicates: bool = True
    split: bool = True
    ratios: tuple[float, float, float] = (0.8, 0.1, 0.1)
    seed: int = 42
    format: Literal["json", "jsonl", "csv"] = "jsonl"

    @field_validator("ratios")
    @classmethod
    def valid_ratios(cls, value):
        if any(r < 0 for r in value) or abs(sum(value) - 1) > 1e-6 or value[0] <= 0:
            raise ValueError("Ratios must be non-negative, add up to 1, and include a training share")
        return value
