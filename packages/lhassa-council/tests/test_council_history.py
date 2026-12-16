"""Every Council call lands in the append-only history, without secrets."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import lhassa.config as _lc
from lhassa.council import history

from conftest import TOKEN, history_lines


def test_a_read_and_a_write_are_recorded():
    history.record_read("today_overview", via="digest", ok=True, counts={"tasks": 3})
    history.record_write("create_task", via="telegram", ok=True, council_id="abc", title="Call the notary", corr="c1")
    lines = history_lines()
    assert [(x["t"], x["tool"], x["via"]) for x in lines] == [("read", "today_overview", "digest"), ("write", "create_task", "telegram")]
    assert lines[0]["counts"] == {"tasks": 3} and lines[0]["source"] == "council"
    assert lines[1]["title"] == "Call the notary" and lines[1]["corr"] == "c1" and lines[1]["council_id"] == "abc"


def test_the_file_is_private_and_per_day():
    history.record_read("list_tasks", via="cli", ok=True)
    history.close_all()
    files = list(Path(_lc.Config.records_dir).glob("*/council/*.jsonl"))
    assert len(files) == 1
    assert stat.S_IMODE(os.stat(files[0]).st_mode) == 0o600


def test_a_title_is_cut_and_a_withheld_path_is_replaced():
    history.record_write("create_task", via="cli", ok=True, title="x" * 300)
    history.record_write("create_task", via="cli", ok=True, title="copy ~/.ssh/id_ed25519 now")
    a, b = history_lines()
    assert len(a["title"]) == 80
    assert b["title"] == "<withheld>"


def test_a_failed_call_records_the_kind_not_the_message():
    history.record_read("today_overview", via="waybar", ok=False, error="auth")
    (line,) = history_lines()
    assert line["ok"] is False and line["error"] == "auth"


def test_connect_records_scopes_never_the_token():
    history.record("connect", {"scopes": "tasks:read,tasks:write", "token_name": "Lhassa", "via": "cli"})
    raw = " ".join(json.dumps(x) for x in history_lines())
    assert "tasks:read" in raw and TOKEN not in raw


def test_a_bad_sink_never_raises(monkeypatch):
    monkeypatch.setattr(_lc.Config, "records_dir", "/proc/nope/not-writable")
    history.record_read("list_tasks", via="cli", ok=True)  # must not raise
    history.record("anything", {"x": object()})  # an unserialisable value is not fatal either
