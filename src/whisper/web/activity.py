"""Geometry for the activity graph: mirrored columns, created above the line, deleted below."""

from dataclasses import dataclass, field
from datetime import date

from whisper.schemas import ActivityDay

WIDTH = 420
HEIGHT = 112
MIN_PEAK = 4  # one note on a quiet month does not draw a full-height column
MIN_STEP = 2.5  # a non-empty segment: at least 1.5 px drawn plus the 1 px gap, even beside a huge day


@dataclass(frozen=True)
class Bar:
    x: float
    y: float
    w: float
    h: float
    who: str  # "agent" or "human"


@dataclass(frozen=True)
class ChartDay:
    title: str
    bars: list[Bar]


@dataclass(frozen=True)
class Chart:
    days: list[ChartDay]
    created: int
    deleted: int
    first_label: str
    label: str
    width: int = WIDTH
    height: int = HEIGHT
    mid: float = field(default=HEIGHT / 2)

    @property
    def bars(self) -> list[Bar]:
        return [bar for day in self.days for bar in day.bars]


def _label(day: date) -> str:
    return f"{day.day} {day.strftime('%b')}"


def _part(total: int, verb: str, agents: int, humans: int) -> str:
    who = [f"{n} {name}{'' if n == 1 else 's'}"
           for n, name in ((agents, "agent"), (humans, "human")) if n]
    return f"{total} {verb} ({', '.join(who)})"


def _title(d: ActivityDay) -> str:
    parts = []
    if created := d.created_agent + d.created_human:
        parts.append(_part(created, "created", d.created_agent, d.created_human))
    if deleted := d.deleted_agent + d.deleted_human:
        parts.append(_part(deleted, "deleted", d.deleted_agent, d.deleted_human))
    return f"{_label(d.day)}: {', '.join(parts) or 'nothing'}"


def chart(days: list[ActivityDay]) -> Chart:
    mid = HEIGHT / 2
    peak = max([MIN_PEAK] + [max(d.created_agent + d.created_human,
                                 d.deleted_agent + d.deleted_human) for d in days])
    # The scale leaves room for one minimum-height segment on top of the tallest column.
    unit = (mid - 4 - MIN_STEP) / peak
    slot = WIDTH / len(days)
    width = round(slot * 0.62)
    out = []
    for n, d in enumerate(days):
        x = round(n * slot + (slot - width) / 2, 1)
        bars = []
        edge = mid - 1  # created columns grow up from just above the line, agents first
        for count, who in ((d.created_agent, "agent"), (d.created_human, "human")):
            if count:
                step = max(count * unit, MIN_STEP)
                edge -= step
                bars.append(Bar(x, round(edge, 1), width, round(step - 1, 1), who))
        edge = mid + 1  # deleted columns hang down from just below it
        for count, who in ((d.deleted_agent, "agent"), (d.deleted_human, "human")):
            if count:
                step = max(count * unit, MIN_STEP)
                bars.append(Bar(x, round(edge + 1, 1), width, round(step - 1, 1), who))
                edge += step
        out.append(ChartDay(_title(d), bars))
    created = sum(d.created_agent + d.created_human for d in days)
    deleted = sum(d.deleted_agent + d.deleted_human for d in days)
    return Chart(
        days=out, created=created, deleted=deleted, first_label=_label(days[0].day),
        label=("Whispers created and deleted per day over the last 30 days: "
               f"{created} created, {deleted} deleted"),
    )
