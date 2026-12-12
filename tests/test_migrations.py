import pytest

from whisper import migrations
from whisper.db import database
from whisper.migrations import SCHEMA_VERSION, SchemaMigration, migrate
from whisper.models import Activity, Note


def test_fresh_database_is_at_version_2(db):
    assert SCHEMA_VERSION == 2
    assert Note.table_exists()
    assert Activity.table_exists()
    assert Activity.select().count() == 0
    assert SchemaMigration.select().count() == 1
    assert SchemaMigration.select().first().version == 2


def test_migrate_is_idempotent(db):
    migrate()
    migrate()
    assert SchemaMigration.select().count() == 1
    assert SchemaMigration.select().first().version == 2


def test_a_failing_step_rolls_back(db, monkeypatch):
    def step3(migrator):
        database.execute_sql("CREATE TABLE should_not_exist (id INTEGER)")
        raise RuntimeError("boom")

    monkeypatch.setattr(migrations, "SCHEMA_VERSION", 3)
    monkeypatch.setattr(migrations, "STEPS", (*migrations.STEPS[:2], step3))
    with pytest.raises(RuntimeError, match="boom"):
        migrate()
    assert SchemaMigration.select().first().version == 2
    assert not database.table_exists("should_not_exist")


def test_step_one_does_not_depend_on_the_live_model(tmp_path, monkeypatch):
    from whisper.db import open_database

    def refuse(*args, **kwargs):
        raise AssertionError("step 1 must not build the table from the current model")

    monkeypatch.setattr(Note, "create_table", refuse)
    open_database(tmp_path / "fresh.db")
    try:
        assert Note.table_exists()
        assert database.table_exists("notes")
    finally:
        database.close()


def test_step_two_does_not_depend_on_the_live_model(tmp_path, monkeypatch):
    from whisper.db import open_database

    def refuse(*args, **kwargs):
        raise AssertionError("step 2 must not build the table from the current model")

    monkeypatch.setattr(Activity, "create_table", refuse)
    open_database(tmp_path / "fresh.db")
    try:
        assert database.table_exists("activity")
    finally:
        database.close()


def test_version_1_upgrades_and_backfills_creations(tmp_path):
    from peewee import SqliteDatabase

    from whisper.db import open_database

    path = tmp_path / "old.db"
    old = SqliteDatabase(str(path))
    for sql in migrations.NOTES_V1:
        old.execute_sql(sql)
    old.execute_sql('CREATE TABLE "schema_migrations" ("id" INTEGER NOT NULL PRIMARY KEY, '
                    '"version" INTEGER NOT NULL)')
    old.execute_sql('INSERT INTO "schema_migrations" ("version") VALUES (1)')
    notes = [("aaaaaa", "agent", "2026-12-01T09:00:00+00:00", None),
             ("bbbbbb", "human", "2026-12-02T10:00:00+00:00", "2026-12-03T10:00:00+00:00")]
    for note_id, author, created, deleted in notes:
        old.execute_sql(
            'INSERT INTO "notes" ("id", "body", "author_type", "color", "created_at", '
            '"updated_at", "deleted_at", "version", "search_text") '
            "VALUES (?, 'secret body', ?, 'default', ?, ?, ?, 1, '')",
            (note_id, author, created, created, deleted))
    old.close()

    open_database(path)
    try:
        assert SchemaMigration.select().first().version == 2
        rows = [(a.at.isoformat(), a.kind, a.author_type)
                for a in Activity.select().order_by(Activity.at)]
        assert rows == [("2026-12-01T09:00:00+00:00", "created", "agent"),
                        ("2026-12-02T10:00:00+00:00", "created", "human")]
    finally:
        database.close()


def test_a_newer_database_refuses_to_start(db):
    from whisper.settings import StartupError

    SchemaMigration.update(version=SCHEMA_VERSION + 1).execute()
    with pytest.raises(StartupError, match="newer"):
        migrate()
    assert SchemaMigration.select().first().version == SCHEMA_VERSION + 1
