import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class StartupError(Exception):
    """Raised when the environment cannot produce valid settings."""


@dataclass(frozen=True)
class Settings:
    db_path: Path
    commit: str = "dev"
    tz: str = "UTC"
    allowed_hosts: tuple[str, ...] = ()

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        if env is None:
            env = os.environ
        raw = env.get("WHISPER_DB_PATH")
        if not raw:
            raise StartupError("WHISPER_DB_PATH is not set")
        tz = env.get("TZ") or "UTC"
        try:
            ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise StartupError(f"unknown time zone: {tz}") from exc
        hosts = tuple(
            host.strip().lower()
            for host in (env.get("WHISPER_ALLOWED_HOSTS") or "").split(",")
            if host.strip()
        )
        return cls(db_path=Path(raw), commit=env.get("WHISPER_COMMIT") or "dev", tz=tz,
                   allowed_hosts=hosts)
