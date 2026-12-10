from datetime import datetime, timezone
from pathlib import Path

from peewee import DatabaseProxy, SqliteDatabase, TextField

database = DatabaseProxy()


class UTCDateTime(TextField):
    def db_value(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        return value.astimezone(timezone.utc).isoformat()

    def python_value(self, value: str | None) -> datetime | None:
        if value is None:
            return None
        return datetime.fromisoformat(value)


def open_database(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    database.initialize(
        SqliteDatabase(
            str(path),
            pragmas={
                "journal_mode": "wal",
                "busy_timeout": 5000,
                "foreign_keys": 1,
                "secure_delete": "on",
            },
        )
    )
    database.connect(reuse_if_open=True)
    # Imported here because migrations imports this module.
    from whisper.migrations import migrate

    migrate()
