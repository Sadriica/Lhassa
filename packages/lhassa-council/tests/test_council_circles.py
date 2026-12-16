"""Circle birthdays and cadence: pure date logic, plus the feature-detected fetch."""

from __future__ import annotations

from datetime import date

from lhassa.council import circles
from lhassa.council.circles import Member, compute

TODAY = date(2026, 12, 15)


def test_birthdays_inside_the_window_only():
    got = compute([
        Member("Ana", birthday="1990-12-15"),   # today
        Member("Beto", birthday="12-16"),       # tomorrow, no year
        Member("Caro", birthday="1985-12-20"),  # in 5 days
        Member("Dani", birthday="1985-12-30"),  # outside 7 days
        Member("Eli", birthday="1985-12-14"),   # yesterday: next one is a year away
    ], TODAY)
    assert [(r.name, r.days) for r in got] == [("Ana", 0), ("Beto", 1), ("Caro", 5)]
    assert got[0].text == "It is Ana's birthday today."
    assert got[1].text == "Beto's birthday is tomorrow."
    assert got[2].text == "Caro's birthday is in 5 days."


def test_the_window_wraps_over_new_year():
    got = compute([Member("Fran", birthday="01-02")], date(2026, 12, 30))
    assert [(r.name, r.days) for r in got] == [("Fran", 3)]


def test_a_leap_day_birthday_is_celebrated_on_the_28th_in_a_common_year():
    got = compute([Member("Gus", birthday="2000-02-29")], date(2027, 2, 27))
    assert [(r.name, r.days) for r in got] == [("Gus", 1)]


def test_cadence_overdue():
    got = compute([
        Member("Hana", cadence_days=14, last_contact="2026-11-20T10:00:00Z"),  # 25 days ago: 11 overdue
        Member("Ivo", cadence_days=30, last_contact="2026-12-10T10:00:00Z"),   # fine
        Member("Jo", cadence_days=7),                                           # never contacted: no data, no nag
    ], TODAY)
    assert [(r.kind, r.name, r.days) for r in got] == [("cadence", "Hana", 11)]
    assert "25 days" in got[0].text and "every 14" in got[0].text


def test_birthdays_come_before_cadence_and_nearest_first():
    got = compute([
        Member("Kai", cadence_days=7, last_contact="2026-11-01T00:00:00Z"),
        Member("Lia", birthday="12-18"),
        Member("Max", birthday="12-16"),
    ], TODAY)
    assert [r.name for r in got] == ["Max", "Lia", "Kai"]


def test_garbage_is_ignored():
    got = compute([Member("Nia", birthday="not-a-date"), Member("Oli", birthday="13-45"), Member("Pia", cadence_days=3, last_contact="??")], TODAY)
    assert got == []


def test_a_reminder_key_is_stable_per_person_and_occasion():
    a = compute([Member("Ana", birthday="1990-12-15")], TODAY)[0]
    b = compute([Member("Ana", birthday="1990-12-15")], TODAY)[0]
    assert a.key == b.key == "birthday:Ana:2026-12-15"


async def test_circles_are_none_when_the_token_has_no_circles_tool(council):
    assert await circles.fetch_members() is None  # list_circles is not among the tools
    assert await circles.reminders() == []
    assert await circles.digest_lines() == []
    assert [c for c in council.calls if c[0] == "list_circles"] == []


async def test_circles_are_used_when_council_offers_them(council):
    council.tools.append("list_circles")
    council.responses["list_circles"] = {"members": [
        {"name": "Ana", "birthday": "1990-12-16", "cadenceDays": 14, "lastContactAt": "2026-12-14T00:00:00Z"},
        {"name": "", "birthday": "1990-12-16"},
        "junk",
    ]}
    found = await circles.reminders(today_=TODAY)
    assert [(r.kind, r.name) for r in found] == [("birthday", "Ana")]
    assert circles.TOOL in [c[0] for c in council.calls]
