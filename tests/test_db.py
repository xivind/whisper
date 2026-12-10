from whisper.db import UTCDateTime
from whisper.models import Note

from .conftest import FIXED_NOW


def test_pragmas(db):
    assert db.pragma("journal_mode") == "wal"
    assert db.pragma("busy_timeout") == 5000
    assert db.pragma("foreign_keys") == 1
    assert db.pragma("secure_delete") == 1


def test_utc_datetime_round_trip():
    field = UTCDateTime()
    assert field.db_value(FIXED_NOW) == "2026-12-10T12:00:00+00:00"
    assert field.python_value("2026-12-10T12:00:00+00:00") == FIXED_NOW
    assert field.db_value(None) is None
    assert field.python_value(None) is None


def test_a_note_keeps_aware_timestamps(db):
    Note.create(id="jd3k9x", body="hi", author_type="human", color="default",
                created_at=FIXED_NOW, updated_at=FIXED_NOW, version=1, search_text="hi")
    note = Note.get_by_id("jd3k9x")
    assert note.created_at == FIXED_NOW
    assert note.created_at.tzinfo is not None
    assert note.deleted_at is None
    assert note.extra is None


def test_health_answers_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_is_503_when_the_database_is_closed(client):
    from whisper.db import database

    database.obj.autoconnect = False
    database.close()
    assert client.get("/health").status_code == 503
