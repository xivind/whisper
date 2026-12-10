import logging
from datetime import timedelta
from pathlib import Path

import pytest

from whisper.errors import (
    AmbiguousId,
    InvalidId,
    NoteInTrash,
    NoteNotFound,
    NoteNotInTrash,
    VersionConflict,
)
from whisper.models import Note
from whisper.schemas import AuthorType, Color, NoteCreate, NoteUpdate
from whisper.service import Service

from .conftest import FIXED_NOW


def test_create_fills_the_defaults(service):
    note = service.create_note(NoteCreate(body="hello", author_type="agent"), actor="web")
    assert len(note.id) == 6
    assert note.version == 1
    assert note.created_at == FIXED_NOW and note.updated_at == FIXED_NOW
    assert note.deleted_at is None and note.purge_at is None
    assert note.color is Color.default
    assert note.author_type is AuthorType.agent


def test_create_round_trips_title_author_and_extra(service):
    note = service.create_note(
        NoteCreate(body="b", author_type="human", title="T", author_name="pi",
                   color="yellow", extra={"k": [1, 2]}), actor="web")
    assert (note.title, note.author_name, note.color.value) == ("T", "pi", "yellow")
    assert note.extra == {"k": [1, 2]}
    assert service.get_note(note.id).extra == {"k": [1, 2]}


def test_an_empty_extra_is_stored_as_none(service):
    note = service.create_note(NoteCreate(body="b", author_type="human", extra={}), actor="web")
    assert note.extra is None


def test_create_logs_the_actor_and_author_but_never_the_body(service, caplog):
    with caplog.at_level(logging.INFO, logger="whisper.service"):
        note = service.create_note(
            NoteCreate(body="SECRET BODY", author_type="agent", author_name="claude-code"),
            actor="mcp:claude-code")
    line = caplog.text
    assert "create_note" in line and note.id in line
    assert "mcp:claude-code" in line and "agent" in line
    assert "SECRET BODY" not in line


def test_create_retries_when_an_id_collides(service, monkeypatch):
    Note.create(id="aaaaaa", body="taken", author_type="human", color="default",
                created_at=FIXED_NOW, updated_at=FIXED_NOW, version=1, search_text="taken")
    ids = iter(["aaaaaa", "bbbbbb"])
    monkeypatch.setattr("whisper.service.new_id", lambda: next(ids))
    note = service.create_note(NoteCreate(body="mine", author_type="human"), actor="web")
    assert note.id == "bbbbbb"


def test_get_accepts_a_full_id_a_prefix_and_a_hash(service):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    assert service.get_note(note.id).id == note.id
    assert service.get_note(note.id[:3].upper()).id == note.id
    assert service.get_note("#" + note.id[:4]).id == note.id


def test_get_reports_missing_short_and_ambiguous_refs(service, monkeypatch):
    with pytest.raises(NoteNotFound):
        service.get_note("999999")
    with pytest.raises(InvalidId):
        service.get_note("zz")
    ids = iter(["jd3aaa", "jd3bbb"])
    monkeypatch.setattr("whisper.service.new_id", lambda: next(ids))
    service.create_note(NoteCreate(body="one", author_type="human"), actor="web")
    service.create_note(NoteCreate(body="two", author_type="human", title="Plans"), actor="web")
    with pytest.raises(AmbiguousId) as exc:
        service.get_note("jd3")
    assert "jd3aaa" in str(exc.value) and "jd3bbb (Plans)" in str(exc.value)


def test_list_sorts_newest_updated_first_with_id_as_the_tie_break(service, clock):
    first = service.create_note(NoteCreate(body="one", author_type="human"), actor="web")
    clock.advance(minutes=1)
    second = service.create_note(NoteCreate(body="two", author_type="human"), actor="web")
    assert [n.id for n in service.list_notes()] == [second.id, first.id]
    clock.advance(minutes=1)
    third = service.create_note(NoteCreate(body="three", author_type="human"), actor="web")
    fourth = service.create_note(NoteCreate(body="four", author_type="human"), actor="web")
    same_moment = sorted([third.id, fourth.id], reverse=True)
    assert [n.id for n in service.list_notes()][:2] == same_moment


def test_list_filters_by_colour_and_author_and_clamps_the_limit(service):
    service.create_note(NoteCreate(body="a", author_type="human", color="yellow"), actor="web")
    service.create_note(NoteCreate(body="b", author_type="agent", color="blue"), actor="web")
    assert len(service.list_notes(color="yellow")) == 1
    assert len(service.list_notes(author_type="agent")) == 1
    assert len(service.list_notes(limit=0)) == 1
    assert len(service.list_notes(limit=10_000)) == 2


def test_search_folds_non_ascii_case(service):
    note = service.create_note(NoteCreate(body="BLÅ", author_type="human"), actor="web")
    assert [n.id for n in service.list_notes(q="blå")] == [note.id]
    assert [n.id for n in service.list_notes(q="BLÅ")] == [note.id]


def test_search_treats_percent_underscore_and_backslash_as_literals(service):
    percent = service.create_note(NoteCreate(body="100% sure", author_type="human"), actor="web")
    service.create_note(NoteCreate(body="1000 sure", author_type="human"), actor="web")
    underscore = service.create_note(NoteCreate(body="a_b", author_type="human"), actor="web")
    service.create_note(NoteCreate(body="axb", author_type="human"), actor="web")
    backslash = service.create_note(NoteCreate(body="a\\b", author_type="human"), actor="web")
    assert [n.id for n in service.list_notes(q="100%")] == [percent.id]
    assert [n.id for n in service.list_notes(q="a_b")] == [underscore.id]
    assert [n.id for n in service.list_notes(q="a\\b")] == [backslash.id]


def test_update_is_partial_and_bumps_the_version(service, clock):
    note = service.create_note(NoteCreate(body="body", author_type="human", title="old"), actor="web")
    clock.advance(minutes=1)
    updated = service.update_note(note.id, NoteUpdate(expected_version=1, title="new"), actor="web")
    assert (updated.title, updated.body, updated.version) == ("new", "body", 2)
    assert updated.updated_at == clock.now
    assert service.list_notes(q="new") and not service.list_notes(q="old")


def test_an_empty_title_clears_it_and_an_empty_extra_clears_that(service):
    note = service.create_note(NoteCreate(body="b", author_type="human", title="t", extra={"a": 1}),
                               actor="web")
    updated = service.update_note(note.id, NoteUpdate(expected_version=1, title="", extra={}),
                                  actor="web")
    assert updated.title is None and updated.extra is None


def test_an_update_that_changes_nothing_keeps_the_version(service, clock):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    clock.advance(minutes=1)
    same = service.update_note(note.id, NoteUpdate(expected_version=1), actor="web")
    assert same.version == 1 and same.updated_at == note.updated_at


def test_a_stale_version_is_rejected_and_leaves_the_note_alone(service):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    service.update_note(note.id, NoteUpdate(expected_version=1, body="first"), actor="web")
    with pytest.raises(VersionConflict) as exc:
        service.update_note(note.id, NoteUpdate(expected_version=1, body="second"), actor="web")
    assert exc.value.current.body == "first"
    assert service.get_note(note.id).body == "first"


def test_two_writers_cannot_both_win(service):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    service.update_note(note.id, NoteUpdate(expected_version=1, body="web"), actor="web")
    with pytest.raises(VersionConflict):
        service.update_note(note.id, NoteUpdate(expected_version=1, body="mcp"), actor="mcp:agent")


def test_update_logs_the_actor_but_not_the_body(service, caplog):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    with caplog.at_level(logging.INFO, logger="whisper.service"):
        service.update_note(note.id, NoteUpdate(expected_version=1, body="NEW SECRET"), actor="web")
    assert "update_note" in caplog.text and note.id in caplog.text
    assert "NEW SECRET" not in caplog.text


def test_delete_moves_a_note_to_the_trash_without_touching_its_content(service, clock):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    clock.advance(hours=1)
    trashed = service.delete_note(note.id, actor="web")
    assert trashed.deleted_at == clock.now
    assert trashed.updated_at == note.updated_at and trashed.version == 1
    assert trashed.purge_at == clock.now + timedelta(hours=48)
    assert service.list_notes() == []
    assert [n.id for n in service.list_notes(trash=True)] == [note.id]
    assert service.count_trash() == 1


def test_delete_is_idempotent_and_keeps_the_first_deleted_at(service, clock):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    first = service.delete_note(note.id, actor="web")
    clock.advance(hours=1)
    second = service.delete_note(note.id, actor="web")
    assert second.deleted_at == first.deleted_at


def test_restore_is_idempotent(service):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    service.delete_note(note.id, actor="web")
    assert service.restore_note(note.id, actor="web").deleted_at is None
    assert service.restore_note(note.id, actor="web").deleted_at is None
    assert service.count_trash() == 0


def test_editing_a_trashed_note_is_refused(service):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    service.delete_note(note.id, actor="web")
    with pytest.raises(NoteInTrash):
        service.update_note(note.id, NoteUpdate(expected_version=1, body="x"), actor="web")


def test_purge_requires_the_trash_and_then_removes_the_row(service):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    with pytest.raises(NoteNotInTrash):
        service.purge_note(note.id, actor="web")
    service.delete_note(note.id, actor="web")
    service.purge_note(note.id, actor="web")
    with pytest.raises(NoteNotFound):
        service.get_note(note.id)


def test_purge_expired_uses_the_48_hour_boundary(service, clock):
    old = service.create_note(NoteCreate(body="old", author_type="human"), actor="web")
    service.delete_note(old.id, actor="web")
    clock.advance(hours=47, minutes=59)
    assert service.purge_expired() == 0
    clock.advance(minutes=1)
    assert service.purge_expired() == 1
    with pytest.raises(NoteNotFound):
        service.get_note(old.id)


def test_the_trash_hides_expired_notes_between_purge_runs(service, clock):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    service.delete_note(note.id, actor="web")
    clock.advance(hours=49)
    assert service.list_notes(trash=True) == []
    assert service.count_trash() == 0


def test_empty_trash_removes_everything_and_returns_the_count(service):
    a = service.create_note(NoteCreate(body="a", author_type="human"), actor="web")
    b = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    service.delete_note(a.id, actor="web")
    service.delete_note(b.id, actor="web")
    assert service.empty_trash(actor="web") == 2
    assert service.count_trash() == 0
    assert service.empty_trash(actor="web") == 0


def test_a_purged_note_is_gone_from_the_database_and_its_wal(service, tmp_path):
    marker = "MARKER-7f3c9a"
    note = service.create_note(NoteCreate(body=f"secret {marker}", author_type="human"), actor="web")
    service.delete_note(note.id, actor="web")
    service.purge_note(note.id, actor="web")
    assert Note.select().where(Note.id == note.id).count() == 0
    db_path = tmp_path / "whisper.db"
    for path in (db_path, Path(str(db_path) + "-wal")):
        if path.exists():
            assert marker.encode() not in path.read_bytes(), path


def test_a_save_with_the_same_values_keeps_the_version(service, clock):
    note = service.create_note(
        NoteCreate(body="b", author_type="human", title="t", color="blue", extra={"a": 1}),
        actor="web")
    clock.advance(minutes=1)
    same = service.update_note(note.id, NoteUpdate(expected_version=1, title=" t ", body="b",
                                                   color="blue", extra={"a": 1}), actor="web")
    assert same.version == 1 and same.updated_at == note.updated_at


def test_an_update_racing_a_trash_is_refused(service, clock, monkeypatch):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    resolve = service._resolve
    stale = {}

    def resolve_then_trash(ref):
        found = resolve(ref)
        if not stale:  # the note is trashed after the service read it
            stale["done"] = True
            Note.update(deleted_at=clock.now).where(Note.id == found.id).execute()
        return found

    monkeypatch.setattr(service, "_resolve", resolve_then_trash)
    with pytest.raises(NoteInTrash):
        service.update_note(note.id, NoteUpdate(expected_version=1, body="x"), actor="web")
    assert Note.get_by_id(note.id).body == "b"


def test_an_ambiguous_prefix_lists_up_to_five_candidates(service, monkeypatch):
    ids = iter([f"jd3aa{c}" for c in "0123456"])
    monkeypatch.setattr("whisper.service.new_id", lambda: next(ids))
    for _ in range(7):
        service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    with pytest.raises(AmbiguousId) as exc:
        service.get_note("jd3")
    message = str(exc.value)
    assert all(f"jd3aa{c}" in message for c in "01234")
    assert "jd3aa5" not in message and "and more" in message


def test_purge_expired_retries_the_checkpoint_with_nothing_to_purge(service, monkeypatch):
    calls = []
    monkeypatch.setattr(service, "_checkpoint", lambda: calls.append(True))
    assert service.purge_expired() == 0
    assert calls == [True]
