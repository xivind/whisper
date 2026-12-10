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
