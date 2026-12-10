import pytest

from whisper import migrations
from whisper.db import database
from whisper.migrations import SCHEMA_VERSION, SchemaMigration, migrate
from whisper.models import Note


def test_fresh_database_is_at_version_1(db):
    assert SCHEMA_VERSION == 1
    assert Note.table_exists()
    assert SchemaMigration.select().count() == 1
    assert SchemaMigration.select().first().version == 1


def test_migrate_is_idempotent(db):
    migrate()
    migrate()
    assert SchemaMigration.select().count() == 1
    assert SchemaMigration.select().first().version == 1


def test_a_failing_step_rolls_back(db, monkeypatch):
    def step2(migrator):
        database.execute_sql("CREATE TABLE should_not_exist (id INTEGER)")
        raise RuntimeError("boom")

    monkeypatch.setattr(migrations, "SCHEMA_VERSION", 2)
    monkeypatch.setattr(migrations, "STEPS", (migrations.STEPS[0], step2))
    with pytest.raises(RuntimeError, match="boom"):
        migrate()
    assert SchemaMigration.select().first().version == 1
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


def test_a_newer_database_refuses_to_start(db):
    from whisper.settings import StartupError

    SchemaMigration.update(version=SCHEMA_VERSION + 1).execute()
    with pytest.raises(StartupError, match="newer"):
        migrate()
    assert SchemaMigration.select().first().version == SCHEMA_VERSION + 1
