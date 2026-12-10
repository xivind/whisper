from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def ago(then: datetime | None, now: datetime) -> str:
    if then is None:
        return "never"
    then = then.astimezone(timezone.utc)
    now = now.astimezone(timezone.utc)
    seconds = (now - then).total_seconds()
    if seconds < 60:
        return "just now"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
    hours = int(seconds // 3600)
    if hours < 24:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = (now.date() - then.date()).days
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"{days} days ago"
    return then.strftime("%Y-%m-%d")


def purges_in(then: datetime | None, now: datetime) -> str:
    if then is None:
        return "never"
    seconds = (then.astimezone(timezone.utc) - now.astimezone(timezone.utc)).total_seconds()
    if seconds < 3600:
        return "less than an hour"
    hours = int(seconds // 3600)
    return f"{hours} hour{'s' if hours != 1 else ''}"


def utc(then: datetime | None, tz: str = "UTC") -> str:
    if then is None:
        return "never"
    return then.astimezone(ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M %Z")
