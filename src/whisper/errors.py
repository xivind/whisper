from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from whisper.schemas import WhisperOut


class DomainError(Exception):
    message = "Something went wrong."

    def __str__(self) -> str:
        return self.message


class InvalidId(DomainError):
    message = (
        "An id is 3 to 6 characters from 0123456789abcdefghjkmnpqrstvwxyz, "
        "e.g. jd3k9x."
    )


class EmptyNote(DomainError):
    message = "A whisper needs a title or some text."


class NoteNotFound(DomainError):
    message = "No whisper with that id."


class AmbiguousId(DomainError):
    def __init__(self, candidates: list[tuple[str, str]], *, more: bool = False) -> None:
        self.candidates = candidates
        self.message = (
            "That prefix matches more than one whisper: "
            + ", ".join(f"{note_id} ({title})" for note_id, title in candidates)
            + (", and more" if more else "")
            + ". Use more characters."
        )


class NoteInTrash(DomainError):
    message = "That whisper is in the trash. Restore it first."


class NoteNotInTrash(DomainError):
    message = "That whisper is not in the trash."


class VersionConflict(DomainError):
    def __init__(self, current: WhisperOut) -> None:
        self.current = current
        self.message = (
            "This whisper changed since you read it. Read it again, then retry "
            "with the current version."
        )
