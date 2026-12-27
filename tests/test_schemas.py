from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from whisper.errors import AmbiguousId, NoteInTrash, NoteNotInTrash, NoteNotFound, VersionConflict
from whisper.models import Note
from whisper.schemas import AuthorType, Color, NoteCreate, NoteUpdate, WhisperOut

from .conftest import FIXED_NOW


def make_note(**overrides):
    values = dict(id="jd3k9x", title=None, body="hi", author_type="human", author_name=None,
                  color="default", created_at=FIXED_NOW, updated_at=FIXED_NOW,
                  deleted_at=None, version=1, extra=None, search_text="hi")
    values.update(overrides)
    return Note(**values)


def test_create_defaults():
    data = NoteCreate(body="hello", author_type="agent")
    assert data.color is Color.default
    assert data.title is None and data.author_name is None and data.extra is None


def test_create_requires_author_type():
    with pytest.raises(ValidationError):
        NoteCreate(body="hello")
    with pytest.raises(ValidationError):
        NoteCreate(body="hello", author_type="robot")


def test_a_blank_title_becomes_none():
    assert NoteCreate(body="x", author_type="human", title="   ").title is None
    assert NoteCreate(body="x", author_type="human", title="  Hi  ").title == "Hi"


@pytest.mark.parametrize("body", ["", "   ", "\n\t "])
def test_a_note_without_title_and_text_is_rejected(body):
    with pytest.raises(ValidationError, match="A whisper needs a title or some text"):
        NoteCreate(body=body, author_type="human")
    with pytest.raises(ValidationError, match="A whisper needs a title or some text"):
        NoteCreate(title="  ", body=body, author_type="human")


def test_size_limits_are_characters_not_bytes():
    NoteCreate(body="å" * 100_000, author_type="human")
    with pytest.raises(ValidationError):
        NoteCreate(body="å" * 100_001, author_type="human")
    with pytest.raises(ValidationError):
        NoteCreate(body="x", author_type="human", title="t" * 201)
    with pytest.raises(ValidationError):
        NoteCreate(body="x", author_type="human", author_name="n" * 81)
    with pytest.raises(ValidationError):
        NoteCreate(body="x", author_type="human", extra={"k": "v" * 10_000})
    NoteCreate(body="x", author_type="human", extra={"k": "v" * 9_000})


def test_update_requires_a_version_and_normalizes_a_blank_body():
    with pytest.raises(ValidationError):
        NoteUpdate(body="x")
    with pytest.raises(ValidationError):
        NoteUpdate(expected_version=0)
    assert NoteUpdate(expected_version=1, body="  ").body == ""
    assert NoteUpdate(expected_version=1).body is None
    assert NoteUpdate(expected_version=1, title="").title == ""


def test_colour_tokens_match_the_design_profile():
    tokens = Path(__file__).parents[1] / "design" / "whisper" / "tokens.json"
    import json
    names = set(json.loads(tokens.read_text()))
    assert {f"note-{c.value}" for c in Color} <= names
    assert len(Color) == 8


def test_note_out_computes_purge_at():
    assert WhisperOut.from_model(make_note(), trash_hours=48).purge_at is None
    trashed = WhisperOut.from_model(make_note(deleted_at=FIXED_NOW), trash_hours=48)
    assert trashed.purge_at == FIXED_NOW + timedelta(hours=48)
    assert not hasattr(trashed, "search_text")


def test_error_messages_are_stable():
    assert str(NoteNotFound()) == "No whisper with that id."
    assert str(NoteInTrash()) == "That whisper is in the trash. Restore it first."
    assert str(NoteNotInTrash()) == "That whisper is not in the trash."
    ambiguous = str(AmbiguousId([("jd3a1b", "Groceries"), ("jd3c2d", "Plans")]))
    assert "jd3a1b (Groceries)" in ambiguous and "jd3c2d (Plans)" in ambiguous
    assert "more characters" in ambiguous
    conflict = VersionConflict(WhisperOut.from_model(make_note(), trash_hours=48))
    assert "changed since you read it" in str(conflict)
    assert conflict.current.id == "jd3k9x"


def test_body_line_endings_are_normalized():
    assert NoteCreate(body="a\r\nb\rc", author_type="human").body == "a\nb\nc"
    assert NoteUpdate(expected_version=1, body="a\r\nb").body == "a\nb"


def test_an_ambiguous_id_says_when_there_are_more():
    message = str(AmbiguousId([("jd3a1b", "")], more=True))
    assert "jd3a1b ()" in message and "and more" in message


def test_a_title_is_enough():
    assert NoteCreate(title="Hi", author_type="human").body == ""
    assert NoteCreate(title="Hi", body=" \n", author_type="human").body == ""
