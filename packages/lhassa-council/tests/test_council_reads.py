"""Today from Council: cache, backoff, digest lines, Waybar block, history."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


from lhassa.council import reads
import lhassa.config as _lc

from conftest import history_lines

OVERVIEW = {
    "date": "2026-12-15",
    "timeZone": "UTC",
    "tasksDue": [
        {"id": "11111111-aaaa-bbbb-cccc-000000000001", "title": "Call the notary", "dueDate": "2026-12-15", "overdue": False, "priority": 5},
        {"id": "22222222-aaaa-bbbb-cccc-000000000002", "title": "Pay the water bill", "dueDate": "2026-12-10", "overdue": True, "priority": 8},
        {"id": "33333333-aaaa-bbbb-cccc-000000000003", "title": "Reply to Ana", "dueDate": "2026-12-15", "overdue": False, "priority": 8},
        {"id": "44444444-aaaa-bbbb-cccc-000000000004", "title": "Water the plants", "dueDate": "2026-12-15", "overdue": False, "priority": 1},
    ],
    "inboxCount": 2,
    "events": [
        {"id": "e1", "title": "Standup", "startAt": "2026-12-15T09:00:00.000Z", "endAt": None},
        {"id": "e2", "title": "Dentist", "startAt": "2026-12-15T15:00:00.000Z", "endAt": None},
    ],
}


async def test_today_is_one_read_recorded_in_the_history(council):
    council.responses["today_overview"] = OVERVIEW
    snap = await reads.today(via="digest")
    assert len(snap.tasks) == 4 and len(snap.events) == 2 and snap.inbox == 2
    assert council.calls == [("today_overview", {})]
    (line,) = history_lines()
    assert (line["t"], line["tool"], line["via"], line["ok"]) == ("read", "today_overview", "digest", True)
    assert line["counts"] == {"tasks": 4, "events": 2, "inbox": 2}
    assert "Call the notary" not in str(line)  # a read records counts, never content


async def test_a_cache_hit_calls_nothing_and_records_nothing(council):
    council.responses["today_overview"] = OVERVIEW
    await reads.today(via="digest")
    await reads.today(via="waybar")
    await reads.today(via="waybar")
    assert len(council.calls) == 1 and len(history_lines()) == 1


async def test_the_cache_expires_and_force_bypasses_it(council, monkeypatch):
    council.responses["today_overview"] = OVERVIEW
    monkeypatch.setattr(_lc.Config, "council_cache_ttl", 0.0)
    await reads.today(via="a")
    await reads.today(via="b")
    assert len(council.calls) == 2
    monkeypatch.setattr(_lc.Config, "council_cache_ttl", 600.0)
    await reads.today(via="c", force=True)
    assert len(council.calls) == 3


async def test_not_connected_returns_none_without_a_call(disconnected):
    assert await reads.today(via="digest") is None
    assert history_lines() == []


async def test_a_failure_is_recorded_once_then_backs_off(council):
    council.responses["today_overview"] = ConnectionError("down")
    assert await reads.today(via="waybar") is None
    assert await reads.today(via="waybar") is None  # inside the backoff: no second call
    assert len(council.calls) == 1
    (line,) = history_lines()
    assert line["ok"] is False and line["error"] == "network"


async def test_a_stale_snapshot_is_served_when_a_refresh_fails(council, monkeypatch):
    council.responses["today_overview"] = OVERVIEW
    monkeypatch.setattr(_lc.Config, "council_cache_ttl", 0.0)
    first = await reads.today(via="a")
    council.responses["today_overview"] = ConnectionError("down")
    assert await reads.today(via="b") is first


def test_focus_is_the_highest_priority_overdue_first():
    snap = reads._parse(OVERVIEW)
    assert snap.focus["title"] == "Pay the water bill"  # priority 8 and overdue beats priority 8 on time
    assert reads.Today().focus is None


def test_digest_lines_in_lhassas_first_person_voice_english():
    snap = reads._parse(OVERVIEW)
    lines = reads.digest_lines(snap, _lc.Config())
    text = "\n".join(lines)
    assert "4 task(s) due today (1 overdue)" in text
    assert "Focus: Pay the water bill" in text
    assert "2 in your inbox" in text
    assert "2 event(s) today" in text and "Dentist" in text
    assert "…+1" in text  # three names listed, the fourth counted
    assert "\u2014" not in text and "\u2013" not in text


def test_digest_lines_in_spanish():
    class Es:
        digest_language = "es"

    text = "\n".join(reads.digest_lines(reads._parse(OVERVIEW), Es()))
    assert "tarea(s) para hoy" in text and "Foco:" in text and "evento(s) hoy" in text


def test_digest_lines_when_the_day_is_empty():
    snap = reads._parse({"tasksDue": [], "events": [], "inboxCount": 0})
    text = "\n".join(reads.digest_lines(snap))
    assert "no tasks due today" in text and "no events today" in text


def test_a_token_without_events_scope_gives_only_task_lines():
    snap = reads._parse({"tasksDue": [], "inboxCount": 0})
    text = "\n".join(reads.digest_lines(snap))
    assert "events" not in text and "tasks" in text


def test_task_listing_has_short_ids():
    assert reads.task_listing(reads._parse(OVERVIEW))[0].startswith("  11111111  Call the notary")


def test_waybar_block_is_numbers_and_one_time_only():
    snap = reads._parse(OVERVIEW)
    now = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
    block = reads.waybar_block(snap, now=now)
    assert block == {"tasks_due": 4, "events_left": 1, "next_event": "15:00"}
    assert "notary" not in str(block)
    late = reads.waybar_block(snap, now=now + timedelta(hours=10))
    assert late == {"tasks_due": 4, "events_left": 0}


async def test_the_waybar_section_is_none_when_not_connected(disconnected):
    assert await reads.waybar_section() is None


async def test_the_waybar_section_reads_through_the_cache(council):
    council.responses["today_overview"] = OVERVIEW
    block = await reads.waybar_section()
    assert block["tasks_due"] == 4
    await reads.waybar_section()
    assert len(council.calls) == 1


async def test_the_digest_section_adds_lines_and_degrades_to_nothing(council, monkeypatch):
    council.responses["today_overview"] = OVERVIEW
    council.tools = ["today_overview"]  # no circles
    lines = await reads.digest_section(_lc.Config(), "inst", "morning")
    assert any("Council" in line for line in lines)
    council.responses["today_overview"] = ConnectionError("down")
    reads.clear_cache()
    assert await reads.digest_section(_lc.Config(), "inst", "morning") == []


async def test_the_digest_section_can_be_turned_off(council, monkeypatch):
    council.responses["today_overview"] = OVERVIEW
    monkeypatch.setattr(_lc.Config, "council_digest", False)
    assert await reads.digest_section(_lc.Config(), "inst", "morning") == []
    assert council.calls == []


async def test_find_task_by_prefix(council):
    council.responses["list_tasks"] = {"tasks": OVERVIEW["tasksDue"]}
    assert (await reads.find_task("2222"))["title"] == "Pay the water bill"
    assert await reads.find_task("9999") is None
    assert await reads.find_task("12") is None  # too short to be safe
    council.responses["list_tasks"] = {"tasks": [{"id": "abcd1111", "title": "a"}, {"id": "abcd2222", "title": "b"}]}
    assert len(await reads.find_task("abcd")) == 2
    assert [x["t"] for x in history_lines()] == ["read", "read", "read"]
