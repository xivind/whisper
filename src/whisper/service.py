from __future__ import annotations

import logging
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from peewee import IntegrityError

from whisper.clock import Clock, utcnow
from whisper.db import database
from whisper.errors import (
    AmbiguousId,
    EmptyNote,
    InvalidId,
    NoteInTrash,
    NoteNotFound,
    NoteNotInTrash,
    VersionConflict,
)
from whisper.ids import check_ref, new_id
from whisper.models import Activity, Note
from whisper.schemas import (
    ActivityDay,
    AuthorType,
    Color,
    NoteCreate,
    NoteUpdate,
    WhisperOut,
)

BOARD_LIMIT = 500
TRASH_HOURS = 48
TRASH_AGE = timedelta(hours=TRASH_HOURS)
MAX_CANDIDATES = 5
ACTIVITY_DAYS = 30


def search_text(title: str | None, body: str) -> str:
    return ((title or "") + "\n" + body).casefold()


class Service:
    def __init__(self, clock: Clock = utcnow, tz: str = "UTC") -> None:
        self.clock = clock
        self.zone = ZoneInfo(tz)  # the activity graph's days are the page's days
        self.log = logging.getLogger("whisper.service")

    def _now(self) -> datetime:
        return self.clock().astimezone(timezone.utc)

    def _resolve(self, ref: str) -> Note:
        ref = check_ref(ref)
        rows = list(
            Note.select()
            .where(Note.id.startswith(ref))
            .order_by(Note.id)
            .limit(MAX_CANDIDATES + 1)
        )
        if not rows:
            raise NoteNotFound()
        if len(rows) > 1:
            raise AmbiguousId(
                [(note.id, note.title or "") for note in rows[:MAX_CANDIDATES]],
                more=len(rows) > MAX_CANDIDATES,
            )
        return rows[0]

    def create_note(self, data: NoteCreate, *, actor: str) -> WhisperOut:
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
                    Activity.create(at=now, kind="created",
                                    author_type=data.author_type.value)
            except IntegrityError:
                continue
            author = data.author_type.value
            if data.author_name:
                author += f":{data.author_name}"
            self.log.info(
                "create_note id=%s actor=%s author=%s", note.id, actor, author
            )
            return WhisperOut.from_model(note, trash_hours=TRASH_HOURS)
        raise RuntimeError("could not allocate a note id")

    def get_note(self, ref: str) -> WhisperOut:
        return WhisperOut.from_model(self._resolve(ref), trash_hours=TRASH_HOURS)

    def update_note(self, ref: str, data: NoteUpdate, *, actor: str) -> WhisperOut:
        note = self._resolve(ref)
        if note.deleted_at is not None:
            raise NoteInTrash()
        if data.expected_version != note.version:
            raise VersionConflict(WhisperOut.from_model(note, trash_hours=TRASH_HOURS))
        title = note.title
        body = note.body
        # Only a value that differs from the stored one is a change, so a save that
        # repeats the current values does not bump the version.
        changes: dict[str, object] = {}
        if data.title is not None and (data.title.strip() or None) != note.title:
            title = data.title.strip() or None
            changes["title"] = title
        if data.body is not None and data.body != note.body:
            body = data.body
            changes["body"] = body
        if not title and not body:
            raise EmptyNote()
        if data.color is not None and data.color.value != note.color:
            changes["color"] = data.color.value
        if data.extra is not None and (data.extra or None) != note.extra:
            changes["extra"] = data.extra or None
        if not changes:
            return WhisperOut.from_model(note, trash_hours=TRASH_HOURS)
        changes["updated_at"] = self._now()
        changes["version"] = note.version + 1
        changes["search_text"] = search_text(title, body)
        updated = (
            Note.update(**changes)
            .where(
                Note.id == note.id,
                Note.version == data.expected_version,
                Note.deleted_at.is_null(True),
            )
            .execute()
        )
        if updated == 0:
            current = self._resolve(note.id)
            if current.deleted_at is not None:
                raise NoteInTrash()
            raise VersionConflict(WhisperOut.from_model(current, trash_hours=TRASH_HOURS))
        note = self._resolve(note.id)
        author = note.author_type
        if note.author_name:
            author += f":{note.author_name}"
        self.log.info("update_note id=%s actor=%s author=%s", note.id, actor, author)
        return WhisperOut.from_model(note, trash_hours=TRASH_HOURS)

    def list_notes(
        self,
        q: str | None = None,
        color: Color | str | None = None,
        author_type: AuthorType | str | None = None,
        trash: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[WhisperOut]:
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
            matches = Note.search_text.contains(q.casefold())
            try:
                matches |= Note.id.startswith(check_ref(q))
            except InvalidId:
                pass  # not an id, so only the text can match
            query = query.where(matches)
        limit = max(1, min(limit, BOARD_LIMIT))
        offset = max(0, offset)
        query = query.limit(limit).offset(offset)
        return [
            WhisperOut.from_model(note, trash_hours=TRASH_HOURS) for note in query
        ]

    def delete_note(self, ref: str, *, actor: str, by: AuthorType | str) -> WhisperOut:
        note = self._resolve(ref)
        if note.deleted_at is None:
            now = self._now()
            with database.atomic():
                # Only the delete that actually moves the note logs it: a second delete
                # that read the note before the first one wrote changes no row.
                moved = Note.update(deleted_at=now).where(
                    Note.id == note.id, Note.deleted_at.is_null(True)
                ).execute()
                if moved:
                    Activity.create(at=now, kind="deleted", author_type=AuthorType(by).value)
            note = self._resolve(note.id)
        author = note.author_type
        if note.author_name:
            author += f":{note.author_name}"
        self.log.info("delete_note id=%s actor=%s author=%s", note.id, actor, author)
        return WhisperOut.from_model(note, trash_hours=TRASH_HOURS)

    def restore_note(self, ref: str, *, actor: str) -> WhisperOut:
        note = self._resolve(ref)
        if note.deleted_at is not None:
            Note.update(deleted_at=None).where(Note.id == note.id).execute()
            note = self._resolve(note.id)
        author = note.author_type
        if note.author_name:
            author += f":{note.author_name}"
        self.log.info("restore_note id=%s actor=%s author=%s", note.id, actor, author)
        return WhisperOut.from_model(note, trash_hours=TRASH_HOURS)

    def purge_note(self, ref: str, *, actor: str) -> None:
        note = self._resolve(ref)
        if note.deleted_at is None:
            raise NoteNotInTrash()
        author = note.author_type
        if note.author_name:
            author += f":{note.author_name}"
        self._erase([note.id])
        self.log.info("purge_note id=%s actor=%s author=%s", note.id, actor, author)
        return None

    def empty_trash(self, *, actor: str) -> int:
        ids = [
            note.id
            for note in Note.select(Note.id).where(Note.deleted_at.is_null(False))
        ]
        self._erase(ids)
        if ids:
            database.execute_sql("VACUUM")
        self.log.info("empty_trash count=%d actor=%s", len(ids), actor)
        return len(ids)

    def purge_expired(self, now: datetime | None = None) -> int:
        cutoff = (now or self._now()).astimezone(timezone.utc) - TRASH_AGE
        ids = [
            note.id
            for note in Note.select(Note.id).where(
                Note.deleted_at.is_null(False), Note.deleted_at <= cutoff
            )
        ]
        self._erase(ids)
        self.log.info("purge_expired count=%d actor=system", len(ids))
        return len(ids)

    def get_activity(self) -> list[ActivityDay]:
        """Notes created and moved to the trash per day, oldest first, ending today."""
        today = self._now().astimezone(self.zone).date()
        first = today - timedelta(days=ACTIVITY_DAYS - 1)
        days = {first + timedelta(days=n): ActivityDay(day=first + timedelta(days=n))
                for n in range(ACTIVITY_DAYS)}
        start = datetime.combine(first, time(), self.zone).astimezone(timezone.utc)
        for row in Activity.select().where(Activity.at >= start):
            day = days.get(row.at.astimezone(self.zone).date())
            if day is not None:
                field = f"{row.kind}_{row.author_type}"
                setattr(day, field, getattr(day, field) + 1)
        return list(days.values())

    def count_trash(self) -> int:
        return (
            Note.select()
            .where(
                Note.deleted_at.is_null(False),
                Note.deleted_at > self._now() - TRASH_AGE,
            )
            .count()
        )

    def _erase(self, ids: list[str]) -> None:
        if ids:
            with database.atomic():
                Note.delete().where(Note.id.in_(ids)).execute()
        # Also runs with nothing to delete, so the hourly purge retries a checkpoint
        # that an earlier erase could not finish.
        self._checkpoint()

    def _checkpoint(self) -> None:
        cursor = database.execute_sql("PRAGMA wal_checkpoint(TRUNCATE)")
        row = cursor.fetchone()
        if row and row[0]:
            self.log.warning("wal_checkpoint busy after erase: %s", row)
