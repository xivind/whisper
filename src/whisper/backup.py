"""Online backup to stdout: python -m whisper.backup.

Run inside the container by backup-orchestrator, over SSH (production repo,
backup-orchestrator/remote/whisper-export.sh). SQLite's backup API copies one consistent
snapshot, including what is still in the WAL, while the app keeps running. The database is
opened read-only, so nothing is written to it or its WAL, and a missing database fails instead
of being created. The copy is made in memory and written to stdout as a single database file.
"""

import sqlite3
import sys
from pathlib import Path

from whisper.settings import Settings, StartupError


def snapshot(path: Path) -> bytes:
    source = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=60)
    try:
        memory = sqlite3.connect(":memory:")
        try:
            source.backup(memory)
            return memory.serialize()
        finally:
            memory.close()
    finally:
        source.close()


def main() -> int:
    try:
        data = snapshot(Settings.from_env().db_path)
    except (StartupError, sqlite3.Error) as exc:
        print(f"whisper.backup failed: {exc}", file=sys.stderr)
        return 1
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
