from collections.abc import Callable

from peewee import IntegerField, Model
from playhouse.migrate import SqliteMigrator

from whisper.db import database
from whisper.models import Note

SCHEMA_VERSION = 1


class SchemaMigration(Model):
    version = IntegerField()

    class Meta:
        database = database
        table_name = "schema_migrations"


def _create_notes(migrator: SqliteMigrator) -> None:
    Note.create_table()


STEPS: tuple[Callable[[SqliteMigrator], None], ...] = (_create_notes,)


def migrate() -> None:
    with database.atomic():
        database.create_tables([SchemaMigration], safe=True)
        row = SchemaMigration.select().first()
        current = row.version if row else 0
        migrator = SqliteMigrator(database.obj)
        for step in STEPS[current:SCHEMA_VERSION]:
            step(migrator)
        if row is None:
            SchemaMigration.create(version=SCHEMA_VERSION)
        else:
            row.version = SCHEMA_VERSION
            row.save()
