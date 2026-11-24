# SPDX-License-Identifier: AGPL-3.0-or-later
"""The suite must never write the owner's real audit log."""

import asyncio
from pathlib import Path

from lhassa.state import AppState


def test_the_audit_path_is_a_throwaway_during_tests():
    assert AppState._AUDIT_PATH != Path.home() / ".lhassa" / "audit.json"
    assert "conftest_audit.json" in str(AppState._AUDIT_PATH)


def test_replacing_audit_events_writes_only_the_throwaway():
    state = AppState()
    state.replace_audit_events([
        {"ts": 1.0, "action": "shell", "target": "pwd", "source": "agent", "status": "ok", "detail": ""},
    ])
    assert AppState._AUDIT_PATH.exists()
    assert AppState._AUDIT_PATH != Path.home() / ".lhassa" / "audit.json"
    asyncio.run(state.record_audit_event(action="shell", target="ls", source="agent", status="ok"))
    assert "ls" in AppState._AUDIT_PATH.read_text()
