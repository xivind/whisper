from collections.abc import Callable

from peewee import IntegerField, Model
from playhouse.migrate import SqliteMigrator

from whisper.db import database
from whisper.settings import StartupError

SCHEMA_VERSION = 2


class SchemaMigration(Model):
    version = IntegerField()

    class Meta:
        database = database
        table_name = "schema_migrations"


# Each step is frozen: it states the schema as it was at that version and never reads the
# live Note model, so a later step that changes the model cannot break a fresh database.
NOTES_V1 = (
    'CREATE TABLE "notes" ("id" TEXT NOT NULL PRIMARY KEY, "title" TEXT, '
    '"body" TEXT NOT NULL, "author_type" TEXT NOT NULL, "author_name" TEXT, '
    '"color" TEXT NOT NULL, "created_at" TEXT NOT NULL, "updated_at" TEXT NOT NULL, '
    '"deleted_at" TEXT, "version" INTEGER NOT NULL, "extra" TEXT, '
    '"search_text" TEXT NOT NULL)',
    'CREATE INDEX "note_updated_at" ON "notes" ("updated_at")',
    'CREATE INDEX "note_deleted_at" ON "notes" ("deleted_at")',
)


def _create_notes(migrator: SqliteMigrator) -> None:
    for sql in NOTES_V1:
        database.execute_sql(sql)


# One row per note created or moved to the trash, for the activity graph. It holds no
# title, body or note id, so purging a note still erases it.
ACTIVITY_V2 = (
    'CREATE TABLE "activity" ("id" INTEGER NOT NULL PRIMARY KEY, "at" TEXT NOT NULL, '
    '"kind" TEXT NOT NULL, "author_type" TEXT NOT NULL)',
    'CREATE INDEX "activity_at" ON "activity" ("at")',
    # Existing notes count as created; nobody knows who deleted the ones in the trash.
    'INSERT INTO "activity" ("at", "kind", "author_type") '
    'SELECT "created_at", \'created\', "author_type" FROM "notes"',
)


def _create_activity(migrator: SqliteMigrator) -> None:
    for sql in ACTIVITY_V2:
        database.execute_sql(sql)


STEPS: tuple[Callable[[SqliteMigrator], None], ...] = (_create_notes, _create_activity)


def migrate() -> None:
    with database.atomic():
        database.create_tables([SchemaMigration], safe=True)
        row = SchemaMigration.select().first()
        current = row.version if row else 0
        if current > SCHEMA_VERSION:
            raise StartupError(
                f"the database is at schema version {current}, newer than this build "
                f"({SCHEMA_VERSION}); run a newer image"
            )
        migrator = SqliteMigrator(database.obj)
        for step in STEPS[current:SCHEMA_VERSION]:
            step(migrator)
        if row is None:
            SchemaMigration.create(version=SCHEMA_VERSION)
        else:
            row.version = SCHEMA_VERSION
            row.save()
