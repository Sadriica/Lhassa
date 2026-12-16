"""The write actions: validation, the policy re-check, the history, the failure shapes."""

from __future__ import annotations

import pytest

from lhassa.council import writes
from lhassa.council.govern import result_ok

from conftest import TOKEN, history_lines

UUID = "3f2a9c1d-0000-4000-8000-000000000001"


async def test_capture_a_task(council):
    council.responses["create_task"] = {"task": {"id": UUID, "title": "Call the notary", "status": "open"}}
    out = await writes.council_capture({"kind": "task", "title": "  Call   the notary ", "due": "2026-12-16", "priority": "7", "via": "telegram", "corr": "c1"})
    assert out == 'council_capture: task "Call the notary" saved to Council (3f2a9c1d)'
    assert council.calls == [("create_task", {"title": "Call the notary", "dueDate": "2026-12-16", "priority": 7})]
    (line,) = history_lines()
    assert (line["t"], line["tool"], line["via"], line["ok"], line["council_id"], line["corr"]) == ("write", "create_task", "telegram", True, UUID, "c1")
    assert line["title"] == "Call the notary"
    assert result_ok(out)


async def test_capture_a_note(council):
    council.responses["create_note"] = {"note": {"id": UUID, "title": "Ideas", "tags": ["a"]}}
    out = await writes.council_capture({"kind": "note", "title": "Ideas", "content": "a body", "tags": ["a", " ", "b"]})
    assert out.startswith('council_capture: note "Ideas" saved to Council')
    assert council.calls == [("create_note", {"title": "Ideas", "content": "a body", "tags": ["a", "b"]})]
    assert "a body" not in str(history_lines())  # a note body is never kept in the history


@pytest.mark.parametrize("params,why", [
    ({"kind": "task", "title": ""}, "title"),
    ({"kind": "task", "title": "x" * 201}, "title"),
    ({"kind": "task", "title": "x", "due": "tomorrow"}, "YYYY-MM-DD"),
    ({"kind": "task", "title": "x", "priority": 11}, "priority"),
    ({"kind": "task", "title": "x", "priority": "high"}, "priority"),
    ({"kind": "note", "title": "x" * 256}, "title"),
    ({"kind": "note", "title": "x", "content": "y" * 50001}, "50000"),
    ({"kind": "event", "title": "x"}, "task or note"),
])
async def test_invalid_input_never_reaches_council(council, params, why):
    out = await writes.council_capture(params)
    assert why in out and not result_ok(out)
    assert council.calls == []
    assert history_lines()[-1]["ok"] is False


async def test_not_connected_is_a_clean_failure(disconnected):
    out = await writes.council_capture({"kind": "task", "title": "x"})
    assert "lhassa council connect" in out and not result_ok(out)


async def test_a_missing_scope_says_what_to_do(council):
    council.responses["create_task"] = RuntimeError("403 TOKEN_SCOPE_MISSING")
    out = await writes.council_capture({"kind": "task", "title": "x"})
    assert "scope" in out and TOKEN not in out and not result_ok(out)
    assert history_lines()[-1]["error"] == "scope"


async def test_an_action_never_raises(council):
    council.responses["create_task"] = ValueError("boom")
    out = await writes.council_capture({"kind": "task", "title": "x"})
    assert "failed" in out
    assert await writes.council_capture(None) is not None


async def test_complete_a_task(council):
    council.responses["update_task_status"] = {"task": {"id": UUID, "title": "Call the notary", "status": "done"}}
    out = await writes.council_complete_task({"id": UUID, "status": "done", "via": "cli"})
    assert out == 'council_complete_task: task "Call the notary" is done'
    assert council.calls == [("update_task_status", {"id": UUID, "status": "done"})]
    assert result_ok(out) and history_lines()[-1]["tool"] == "update_task_status"


@pytest.mark.parametrize("params", [{"id": "nope"}, {"id": UUID, "status": "deleted"}, {}])
async def test_complete_validates(council, params):
    assert not result_ok(await writes.council_complete_task(params))
    assert council.calls == []


async def test_guarded_runs_only_a_guarded_tool(council):
    council.responses["delete_task"] = {"id": UUID}
    out = await writes.council_guarded({"tool": "delete_task", "arguments": {"id": UUID}})
    assert out == "council_guarded: delete_task done with your approval"
    assert council.calls == [("delete_task", {"id": UUID})]
    (line,) = history_lines()
    assert line["approved"] is True and line["tool"] == "delete_task"


@pytest.mark.parametrize("tool", ["create_task", "create_note", "update_task_status", "today_overview", "list_tasks"])
async def test_the_guarded_door_cannot_run_tools_that_have_their_own_action(council, tool):
    out = await writes.council_guarded({"tool": tool, "arguments": {}})
    assert not result_ok(out) and "own action" in out
    assert council.calls == []


@pytest.mark.parametrize("tool", ["", "a b", "x;y", "../x", "t" * 65])
async def test_guarded_rejects_a_malformed_tool_name(council, tool):
    assert not result_ok(await writes.council_guarded({"tool": tool}))
    assert council.calls == []


async def test_the_capture_action_re_checks_the_policy_table(council, monkeypatch):
    from lhassa.council import policy

    monkeypatch.setattr(policy, "WRITE_TOOLS", frozenset())  # as if the table no longer allowed it
    out = await writes.council_capture({"kind": "task", "title": "x"})
    assert "policy" in out and council.calls == []
