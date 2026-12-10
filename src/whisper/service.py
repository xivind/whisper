from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from peewee import IntegrityError

from whisper.clock import Clock, utcnow
from whisper.db import database
from whisper.errors import AmbiguousId, NoteNotFound
from whisper.ids import check_ref, new_id
from whisper.models import Note
from whisper.schemas import AuthorType, Color, NoteCreate, NoteOut

BOARD_LIMIT = 500
TRASH_HOURS = 48
TRASH_AGE = timedelta(hours=TRASH_HOURS)


def search_text(title: str | None, body: str) -> str:
    return ((title or "") + "\n" + body).casefold()


class Service:
    def __init__(self, clock: Clock = utcnow) -> None:
        self.clock = clock
        self.log = logging.getLogger("whisper.service")

    def _now(self) -> datetime:
        return self.clock().astimezone(timezone.utc)

    def _resolve(self, ref: str) -> Note:
        ref = check_ref(ref)
        rows = list(Note.select().where(Note.id.startswith(ref)).limit(2))
        if not rows:
            raise NoteNotFound()
        if len(rows) > 1:
            raise AmbiguousId([(note.id, note.title or "") for note in rows])
        return rows[0]

    def create_note(self, data: NoteCreate, *, actor: str) -> NoteOut:
        now = self._now()
        for _ in range(5):
            note_id = new_id()
            try:
                with database.atomic():
                    note = Note.create(
                        id=note_id,
                        title=data.title,
                        body=data.body,
                        author_type=data.author_type.value,
                        author_name=data.author_name,
                        color=data.color.value,
                        created_at=now,
                        updated_at=now,
                        version=1,
                        extra=data.extra or None,
                        search_text=search_text(data.title, data.body),
                    )
            except IntegrityError:
                continue
            author = data.author_type.value
            if data.author_name:
                author += f":{data.author_name}"
            self.log.info(
                "create_note id=%s actor=%s author=%s", note.id, actor, author
            )
            return NoteOut.from_model(note, trash_hours=TRASH_HOURS)
        raise RuntimeError("could not allocate a note id")

    def get_note(self, ref: str) -> NoteOut:
        return NoteOut.from_model(self._resolve(ref), trash_hours=TRASH_HOURS)

    def list_notes(
        self,
        q: str | None = None,
        color: Color | str | None = None,
        author_type: AuthorType | str | None = None,
        trash: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[NoteOut]:
        now = self._now()
        query = Note.select()
        if trash:
            query = query.where(
                Note.deleted_at.is_null(False),
                Note.deleted_at > now - TRASH_AGE,
            ).order_by(Note.deleted_at.desc(), Note.id.desc())
        else:
            query = query.where(Note.deleted_at.is_null(True)).order_by(
                Note.updated_at.desc(), Note.id.desc()
            )
        if color is not None:
            query = query.where(Note.color == Color(color).value)
        if author_type is not None:
            query = query.where(Note.author_type == AuthorType(author_type).value)
        if q:
            query = query.where(Note.search_text.contains(q.casefold()))
        limit = max(1, min(limit, BOARD_LIMIT))
        offset = max(0, offset)
        query = query.limit(limit).offset(offset)
        return [
            NoteOut.from_model(note, trash_hours=TRASH_HOURS) for note in query
        ]
