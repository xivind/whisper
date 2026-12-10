from datetime import datetime, timezone

import pytest

from whisper.settings import Settings

FIXED_NOW = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def settings(tmp_path):
    return Settings(db_path=tmp_path / "whisper.db", commit="test-commit")


@pytest.fixture
def clock():
    return lambda: FIXED_NOW
