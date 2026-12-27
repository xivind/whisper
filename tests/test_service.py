import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from whisper.errors import (
    AmbiguousId,
    EmptyNote,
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


def test_search_finds_a_note_by_its_id(service, monkeypatch):
    ids = iter(["k7m2xq", "zzk7m2", "aaaaaa"])
    monkeypatch.setattr("whisper.service.new_id", lambda: next(ids))
    for body in ("first", "second", "see #k7m2xq"):
        service.create_note(NoteCreate(body=body, author_type="human"), actor="web")

    def found(q):
        return {n.body for n in service.list_notes(q=q)}

    for q in ("k7m2xq", "#k7m2xq", "K7M2XQ", " k7m2xq ", "k7m"):
        assert "first" in found(q), q
        assert "second" not in found(q), q  # only the start of an id counts
    assert found("#k7m2xq") == {"first", "see #k7m2xq"}  # text still matches too
    assert found("zz") == set()  # too short for an id, as in a lookup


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
    trashed = service.delete_note(note.id, actor="web", by="human")
    assert trashed.deleted_at == clock.now
    assert trashed.updated_at == note.updated_at and trashed.version == 1
    assert trashed.purge_at == clock.now + timedelta(hours=48)
    assert service.list_notes() == []
    assert [n.id for n in service.list_notes(trash=True)] == [note.id]
    assert service.count_trash() == 1


def test_delete_is_idempotent_and_keeps_the_first_deleted_at(service, clock):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    first = service.delete_note(note.id, actor="web", by="human")
    clock.advance(hours=1)
    second = service.delete_note(note.id, actor="web", by="human")
    assert second.deleted_at == first.deleted_at


def test_restore_is_idempotent(service):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    service.delete_note(note.id, actor="web", by="human")
    assert service.restore_note(note.id, actor="web").deleted_at is None
    assert service.restore_note(note.id, actor="web").deleted_at is None
    assert service.count_trash() == 0


def test_editing_a_trashed_note_is_refused(service):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    service.delete_note(note.id, actor="web", by="human")
    with pytest.raises(NoteInTrash):
        service.update_note(note.id, NoteUpdate(expected_version=1, body="x"), actor="web")


def test_purge_requires_the_trash_and_then_removes_the_row(service):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    with pytest.raises(NoteNotInTrash):
        service.purge_note(note.id, actor="web")
    service.delete_note(note.id, actor="web", by="human")
    service.purge_note(note.id, actor="web")
    with pytest.raises(NoteNotFound):
        service.get_note(note.id)


def test_purge_expired_uses_the_48_hour_boundary(service, clock):
    old = service.create_note(NoteCreate(body="old", author_type="human"), actor="web")
    service.delete_note(old.id, actor="web", by="human")
    clock.advance(hours=47, minutes=59)
    assert service.purge_expired() == 0
    clock.advance(minutes=1)
    assert service.purge_expired() == 1
    with pytest.raises(NoteNotFound):
        service.get_note(old.id)


def test_the_trash_hides_expired_notes_between_purge_runs(service, clock):
    note = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    service.delete_note(note.id, actor="web", by="human")
    clock.advance(hours=49)
    assert service.list_notes(trash=True) == []
    assert service.count_trash() == 0


def test_empty_trash_removes_everything_and_returns_the_count(service):
    a = service.create_note(NoteCreate(body="a", author_type="human"), actor="web")
    b = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    service.delete_note(a.id, actor="web", by="human")
    service.delete_note(b.id, actor="web", by="human")
    assert service.empty_trash(actor="web") == 2
    assert service.count_trash() == 0
    assert service.empty_trash(actor="web") == 0


def test_a_purged_note_is_gone_from_the_database_and_its_wal(service, tmp_path):
    marker = "MARKER-7f3c9a"
    note = service.create_note(NoteCreate(body=f"secret {marker}", author_type="human"), actor="web")
    service.delete_note(note.id, actor="web", by="human")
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


def _today(service):
    return service.get_activity()[-1]


def test_create_records_activity_by_author_type(service):
    service.create_note(NoteCreate(body="a", author_type="agent"), actor="mcp:agent")
    service.create_note(NoteCreate(body="h", author_type="human"), actor="web")
    today = _today(service)
    assert (today.created_agent, today.created_human) == (1, 1)
    assert (today.deleted_agent, today.deleted_human) == (0, 0)


def test_delete_records_who_deleted(service):
    note = service.create_note(NoteCreate(body="a", author_type="human"), actor="web")
    service.delete_note(note.id, actor="mcp:agent", by="agent")
    today = _today(service)
    assert (today.deleted_agent, today.deleted_human) == (1, 0)


def test_deleting_a_trashed_note_records_nothing(service):
    note = service.create_note(NoteCreate(body="a", author_type="human"), actor="web")
    service.delete_note(note.id, actor="web", by="human")
    service.delete_note(note.id, actor="web", by="human")
    assert _today(service).deleted_human == 1


def test_restore_and_purge_record_nothing_and_keep_history(service, clock):
    note = service.create_note(NoteCreate(body="a", author_type="human"), actor="web")
    service.delete_note(note.id, actor="web", by="human")
    service.restore_note(note.id, actor="web")
    service.delete_note(note.id, actor="web", by="human")
    service.purge_note(note.id, actor="web")
    other = service.create_note(NoteCreate(body="b", author_type="human"), actor="web")
    service.delete_note(other.id, actor="web", by="human")
    service.empty_trash(actor="web")
    service.purge_expired(clock() + timedelta(days=3))
    today = _today(service)
    assert (today.created_human, today.deleted_human) == (2, 3)
    assert (today.created_agent, today.deleted_agent) == (0, 0)


def test_get_activity_covers_30_days_with_zeros(service):
    days = service.get_activity()
    assert len(days) == 30
    assert days[0].day == date(2026, 11, 11)
    assert days[-1].day == date(2026, 12, 10)
    assert all(d.created_agent == d.created_human == d.deleted_agent == d.deleted_human == 0
               for d in days)


def test_get_activity_window_edges(service, clock):
    clock.now = FIXED_NOW - timedelta(days=30)
    service.create_note(NoteCreate(body="too old", author_type="human"), actor="web")
    clock.now = FIXED_NOW.replace(hour=0, minute=0)
    service.create_note(NoteCreate(body="midnight", author_type="human"), actor="web")
    clock.now = FIXED_NOW
    days = service.get_activity()
    assert sum(d.created_human for d in days) == 1
    assert days[-1].created_human == 1


def test_get_activity_cuts_days_in_the_display_time_zone(db, clock):
    oslo = Service(clock=clock, tz="Europe/Oslo")
    clock.now = datetime(2026, 12, 9, 23, 30, tzinfo=timezone.utc)  # 00:30 on the 10th in Oslo
    oslo.create_note(NoteCreate(body="late", author_type="agent"), actor="mcp:agent")
    clock.advance(hours=12)
    days = oslo.get_activity()
    assert days[-1].day == date(2026, 12, 10)
    assert days[-1].created_agent == 1
    assert days[-2].created_agent == 0


def test_activity_holds_no_note_content(service, db):
    note = service.create_note(NoteCreate(body="secret", title="t", author_type="human"),
                               actor="web")
    service.delete_note(note.id, actor="web", by="human")
    columns = [c.name for c in db.get_columns("activity")]
    assert columns == ["id", "at", "kind", "author_type"]


def test_a_simultaneous_second_delete_records_nothing(service, monkeypatch):
    # Two deletes that both read the note before either wrote: the second one's read is
    # stale and still shows the note on the board.
    note = service.create_note(NoteCreate(body="a", author_type="human"), actor="web")
    stale = Note.get_by_id(note.id)
    service.delete_note(note.id, actor="web", by="human")
    resolve = Service._resolve
    calls = iter([stale])
    monkeypatch.setattr(Service, "_resolve",
                        lambda self, ref: next(calls, None) or resolve(self, ref))
    service.delete_note(note.id, actor="mcp:agent", by="agent")
    today = _today(service)
    assert (today.deleted_human, today.deleted_agent) == (1, 0)


def test_update_may_clear_one_of_title_and_text(service):
    first = service.create_note(NoteCreate(title="T", body="B", author_type="human"), actor="web")
    cleared = service.update_note(first.id, NoteUpdate(expected_version=1, body=""), actor="web")
    assert (cleared.title, cleared.body, cleared.version) == ("T", "", 2)
    second = service.create_note(NoteCreate(title="T", body="B", author_type="human"), actor="web")
    cleared = service.update_note(second.id, NoteUpdate(expected_version=1, title=""), actor="web")
    assert (cleared.title, cleared.body, cleared.version) == (None, "B", 2)


@pytest.mark.parametrize(("stored", "change"), [
    ({"title": "T"}, {"title": ""}),
    ({"body": "B"}, {"body": ""}),
    ({"title": "T", "body": "B"}, {"title": " ", "body": " "}),
])
def test_update_may_not_leave_a_note_empty(service, stored, change):
    note = service.create_note(NoteCreate(author_type="human", **stored), actor="web")
    with pytest.raises(EmptyNote):
        service.update_note(note.id, NoteUpdate(expected_version=1, **change), actor="web")
    assert service.get_note(note.id) == note


def test_a_stale_version_is_reported_before_an_empty_note(service):
    note = service.create_note(NoteCreate(title="T", body="B", author_type="human"), actor="web")
    service.update_note(note.id, NoteUpdate(expected_version=1, body="B2"), actor="web")
    with pytest.raises(VersionConflict):
        service.update_note(note.id, NoteUpdate(expected_version=1, title="", body=""),
                            actor="web")
