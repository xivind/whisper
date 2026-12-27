from datetime import date, timedelta

from whisper.schemas import ActivityDay
from whisper.web.activity import chart

FIRST = date(2026, 11, 11)


def days(**today):
    out = [ActivityDay(day=FIRST + timedelta(days=n)) for n in range(30)]
    out[-1] = ActivityDay(day=out[-1].day, **today)
    return out


def test_empty_history_draws_no_bars():
    c = chart(days())
    assert c.bars == []
    assert (c.created, c.deleted) == (0, 0)
    assert c.first_label == "11 Nov"
    assert c.label == ("Whispers created and deleted per day over the last 30 days: "
                       "0 created, 0 deleted")


def test_a_burst_day_stays_inside_its_half():
    c = chart(days(created_agent=40, deleted_human=3))
    assert (c.created, c.deleted) == (40, 3)
    for bar in c.bars:
        assert 0 < bar.w < c.width / 30
        if bar.y < c.mid:
            assert bar.y >= 0 and bar.y + bar.h <= c.mid
        else:
            assert bar.y + bar.h <= c.height


def test_one_note_does_not_fill_the_half():
    c = chart(days(created_human=1))
    (bar,) = c.bars
    assert c.mid / 5 < bar.h < c.mid / 3  # about a quarter of its half, not all of it


def test_agents_sit_next_to_the_line():
    c = chart(days(created_agent=1, created_human=1, deleted_agent=1, deleted_human=1))
    up = sorted((b for b in c.bars if b.y < c.mid), key=lambda b: b.y)
    down = sorted((b for b in c.bars if b.y >= c.mid), key=lambda b: b.y)
    assert [b.who for b in up] == ["human", "agent"]
    assert [b.who for b in down] == ["agent", "human"]


def test_day_titles():
    c = chart(days(created_agent=2, created_human=1, deleted_human=1))
    assert c.days[-1].title == "10 Dec: 3 created (2 agents, 1 human), 1 deleted (1 human)"
    assert c.days[0].title == "11 Nov: nothing"
    c = chart(days(created_agent=1))
    assert c.days[-1].title == "10 Dec: 1 created (1 agent)"


def test_one_note_stays_visible_beside_a_huge_day():
    history = days(created_agent=60, created_human=1)
    history[3] = ActivityDay(day=history[3].day, deleted_human=1)
    c = chart(history)
    assert len(c.bars) == 3
    for bar in c.bars:
        assert bar.h >= 1.5
        if bar.y < c.mid:
            assert bar.y >= 0 and bar.y + bar.h <= c.mid
        else:
            assert bar.y + bar.h <= c.height
