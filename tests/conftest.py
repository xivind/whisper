from datetime import datetime, timedelta, timezone

import pytest

from whisper.settings import Settings

FIXED_NOW = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)


class FakeClock:
    def __init__(self, now: datetime = FIXED_NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


@pytest.fixture
def settings(tmp_path):
    return Settings(db_path=tmp_path / "whisper.db", commit="test-commit",
                    allowed_hosts=("testserver",))


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def db(tmp_path):
    from whisper.db import database, open_database

    open_database(tmp_path / "whisper.db")
    yield database
    database.close()


@pytest.fixture
def service(db, clock):
    from whisper.service import Service

    return Service(clock=clock)


@pytest.fixture
def app(settings, clock):
    from whisper.main import create_app

    return create_app(settings, clock=clock, start_purge=False)


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def web_service(client, app):
    return app.state.service
