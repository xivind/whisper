from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Any, cast

from pydantic import BaseModel, Field, field_validator, model_validator

from whisper.errors import EmptyNote
from whisper.models import Note

MAX_TITLE = 200
MAX_BODY = 100_000
MAX_AUTHOR_NAME = 80
MAX_EXTRA = 10_000


class AuthorType(StrEnum):
    human = "human"
    agent = "agent"


class Color(StrEnum):
    default = "default"
    yellow = "yellow"
    green = "green"
    blue = "blue"
    pink = "pink"
    purple = "purple"
    orange = "orange"
    grey = "grey"


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _normalize_body(value: Any) -> Any:
    if isinstance(value, str):
        # Browsers submit textareas with CRLF; agents send LF. Store one form.
        value = value.replace("\r\n", "\n").replace("\r", "\n")
        if not value.strip():
            return ""
    return value


def _check_extra_size(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value is not None and len(json.dumps(value, ensure_ascii=False)) > MAX_EXTRA:
        raise ValueError(f"extra must serialize to at most {MAX_EXTRA} characters.")
    return value


class NoteCreate(BaseModel):
    author_type: AuthorType
    body: str = Field(default="", max_length=MAX_BODY)
    title: str | None = Field(default=None, max_length=MAX_TITLE)
    author_name: str | None = Field(default=None, max_length=MAX_AUTHOR_NAME)
    color: Color = Color.default
    extra: dict[str, Any] | None = None

    @field_validator("body", mode="before")
    @classmethod
    def _one_body_form(cls, value: Any) -> Any:
        return _normalize_body(value)

    @field_validator("title", "author_name")
    @classmethod
    def _strip_optional_text(cls, value: str | None) -> str | None:
        return _blank_to_none(value)

    @field_validator("extra")
    @classmethod
    def _extra_fits(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return _check_extra_size(value)

    @model_validator(mode="after")
    def _has_title_or_text(self) -> NoteCreate:
        if not self.title and not self.body:
            raise ValueError(EmptyNote.message)
        return self


class NoteUpdate(BaseModel):
    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, max_length=MAX_TITLE)
    body: str | None = Field(default=None, max_length=MAX_BODY)
    color: Color | None = None
    extra: dict[str, Any] | None = None

    @field_validator("body", mode="before")
    @classmethod
    def _one_body_form(cls, value: Any) -> Any:
        return _normalize_body(value)

    @field_validator("extra")
    @classmethod
    def _extra_fits(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return _check_extra_size(value)


class WhisperOut(BaseModel):
    id: str
    title: str | None
    body: str
    author_type: AuthorType
    author_name: str | None
    color: Color
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None
    version: int
    extra: dict[str, Any] | None
    purge_at: datetime | None = None

    @classmethod
    def from_model(cls, note: Note, *, trash_hours: int) -> WhisperOut:
        deleted_at = cast(datetime | None, note.deleted_at)
        purge_at = (
            None if deleted_at is None else deleted_at + timedelta(hours=trash_hours)
        )
        return cls(
            id=note.id,
            title=note.title,
            body=note.body,
            author_type=AuthorType(note.author_type),
            author_name=note.author_name,
            color=Color(note.color),
            created_at=note.created_at,
            updated_at=note.updated_at,
            deleted_at=note.deleted_at,
            version=note.version,
            extra=note.extra,
            purge_at=purge_at,
        )


class ActivityDay(BaseModel):
    """One day of the activity graph: whispers created and moved to the trash, by author."""

    day: date
    created_agent: int = 0
    created_human: int = 0
    deleted_agent: int = 0
    deleted_human: int = 0
