import sqlite3

from whisper import backup
from whisper.schemas import AuthorType, NoteCreate

HEADER = b"SQLite format 3\x00"


def add_notes(service, *titles):
    for title in titles:
        service.create_note(NoteCreate(title=title, body=f"{title} body",
                                       author_type=AuthorType.human), actor="test")


def titles_in(data: bytes, tmp_path) -> list[str]:
    copy = tmp_path / "copy.db"
    copy.write_bytes(data)
    conn = sqlite3.connect(copy)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        return [row[0] for row in conn.execute("SELECT title FROM notes ORDER BY title")]
    finally:
        conn.close()


def test_the_copy_includes_what_is_still_in_the_wal(service, tmp_path):
    add_notes(service, "alpha", "beta")
    path = tmp_path / "whisper.db"
    assert (tmp_path / "whisper.db-wal").stat().st_size > 0

    data = backup.snapshot(path)

    assert data.startswith(HEADER)
    assert titles_in(data, tmp_path) == ["alpha", "beta"]


def test_the_backup_writes_nothing_to_the_database_or_its_wal(service, tmp_path):
    add_notes(service, "alpha")
    path, wal = tmp_path / "whisper.db", tmp_path / "whisper.db-wal"
    before = path.read_bytes(), wal.read_bytes()

    backup.snapshot(path)

    assert (path.read_bytes(), wal.read_bytes()) == before


def test_an_open_write_transaction_neither_blocks_nor_leaks_into_the_copy(service, tmp_path):
    add_notes(service, "committed")
    path = tmp_path / "whisper.db"
    writer = sqlite3.connect(path, isolation_level=None)
    try:
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE notes SET title = 'uncommitted'")

        data = backup.snapshot(path)
    finally:
        writer.execute("ROLLBACK")
        writer.close()

    assert titles_in(data, tmp_path) == ["committed"]


def test_main_writes_the_copy_to_stdout(service, tmp_path, monkeypatch, capfdbinary):
    add_notes(service, "alpha")
    monkeypatch.setenv("WHISPER_DB_PATH", str(tmp_path / "whisper.db"))

    assert backup.main() == 0

    out, err = capfdbinary.readouterr()
    assert titles_in(out, tmp_path) == ["alpha"]
    assert err == b""


def test_a_missing_database_fails_without_creating_one(tmp_path, monkeypatch, capfdbinary):
    path = tmp_path / "missing.db"
    monkeypatch.setenv("WHISPER_DB_PATH", str(path))

    assert backup.main() == 1

    out, err = capfdbinary.readouterr()
    assert out == b""
    assert b"whisper.backup failed" in err
    assert not path.exists()


def test_main_fails_without_a_database_path(monkeypatch, capfdbinary):
    monkeypatch.delenv("WHISPER_DB_PATH", raising=False)

    assert backup.main() == 1

    out, err = capfdbinary.readouterr()
    assert out == b""
    assert b"WHISPER_DB_PATH is not set" in err
