from pathlib import Path

import pytest

from whisper.settings import Settings, StartupError


def test_defaults():
    s = Settings.from_env({"WHISPER_DB_PATH": "/data/whisper.db"})
    assert s.db_path == Path("/data/whisper.db")
    assert s.commit == "dev"
    assert s.tz == "UTC"


def test_overrides():
    s = Settings.from_env({"WHISPER_DB_PATH": "x.db", "WHISPER_COMMIT": "abc1234", "TZ": "Europe/Oslo"})
    assert s.db_path == Path("x.db")
    assert s.commit == "abc1234"
    assert s.tz == "Europe/Oslo"


def test_missing_db_path():
    with pytest.raises(StartupError, match="WHISPER_DB_PATH"):
        Settings.from_env({})


def test_unknown_time_zone():
    with pytest.raises(StartupError, match="Mars/Olympus"):
        Settings.from_env({"WHISPER_DB_PATH": "x.db", "TZ": "Mars/Olympus"})


def test_allowed_hosts():
    s = Settings.from_env({"WHISPER_DB_PATH": "x.db",
                           "WHISPER_ALLOWED_HOSTS": " 192.168.1.10, Whisper.LAN ,"})
    assert s.allowed_hosts == ("192.168.1.10", "whisper.lan")
    assert Settings.from_env({"WHISPER_DB_PATH": "x.db"}).allowed_hosts == ()
