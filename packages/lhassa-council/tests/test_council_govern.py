"""Governance: low-risk writes run and are audited, guarded ones wait for approval."""

from __future__ import annotations

import lhassa.config as _lc
from lhassa.core import actions as core_actions
from lhassa.core import db
from lhassa.council import govern
from lhassa.security import approval
from lhassa.security.allowlist import ALLOWLIST

from conftest import history_lines

UUID = "3f2a9c1d-0000-4000-8000-000000000001"
INSTANCE = _lc.Config.instance_id


async def test_a_capture_is_minted_run_and_recorded(council):
    council.responses["create_task"] = {"task": {"id": UUID, "title": "Buy milk", "status": "open"}}
    out = await govern.submit(govern.CAPTURE, {"kind": "task", "title": "Buy milk"}, actor="telegram")
    assert out.state == "done"
    assert out.message == 'council_capture: task "Buy milk" saved to Council (3f2a9c1d)'
    assert council.called("create_task") == [{"title": "Buy milk"}]
    # the task row exists, signed, finished
    (row,) = [t for t in await db.list_tasks(INSTANCE, limit=50) if t["accion"] == "council_capture"]
    assert row["estado"] == "hecha" and row["origen_actor"] == "telegram" and row["firma"]
    # an episode records what happened (the brain's history)
    eps = await db.load_recent_episodes(INSTANCE, 10)
    assert any(e["accion"] == "council_capture" and "saved to Council" in e["resultado"] for e in eps)
    # and the Council history line carries the same correlation id as the task's params
    (line,) = [x for x in history_lines() if x["t"] == "write"]
    assert line["via"] == "telegram" and line["corr"] == row["params"]["corr"]


async def test_a_failed_write_is_reported_and_still_audited(council):
    council.responses["create_task"] = RuntimeError("403 TOKEN_SCOPE_MISSING")
    out = await govern.submit(govern.CAPTURE, {"kind": "task", "title": "x"}, actor="cli")
    assert out.state == "failed" and "scope" in out.message
    assert history_lines()[-1]["ok"] is False


async def test_complete_task_goes_through_the_same_door(council):
    council.responses["update_task_status"] = {"task": {"id": UUID, "title": "Buy milk", "status": "done"}}
    out = await govern.submit(govern.COMPLETE, {"id": UUID, "status": "done"}, actor="cli")
    assert out.state == "done" and council.called("update_task_status")


async def test_a_guarded_write_parks_for_approval_and_calls_nothing(council):
    params = {"tool": "delete_task", "arguments": {"id": UUID}}
    out = await govern.submit(govern.GUARDED, params, actor="cli")
    assert out.state == "parked" and council.calls == []
    pending = await approval.pending(INSTANCE)
    assert [p["payload"]["accion"] for p in pending] == ["council_guarded"]
    (row,) = [t for t in await db.list_tasks(INSTANCE, limit=50) if t["accion"] == "council_guarded"]
    assert row["estado"] == "esperando_aprobacion"
    assert history_lines() == []  # nothing was read or written


async def test_the_owner_can_approve_a_guarded_write_and_only_then_it_runs(council):
    council.responses["delete_task"] = {"id": UUID}
    out = await govern.submit(govern.GUARDED, {"tool": "delete_task", "arguments": {"id": UUID}}, actor="cli")
    (ap,) = await approval.pending(INSTANCE)
    # Lhassa proposed it, so the owner (an authenticated channel) may approve it.
    trusted = approval.TrustedApprover(actor_id="owner", source="test")
    await approval.resolve(INSTANCE, ap["id"], approved=True, approver=trusted)
    from lhassa.core.task import Task

    row = await db.get_task(INSTANCE, out.task_id)
    assert row["estado"] == "pendiente"
    ok, why = await approval.authorize_execution(Task.from_db_row(row))
    assert ok, why
    assert await core_actions.run("council_guarded", row["params"]) == "council_guarded: delete_task done with your approval"
    assert council.calls == [("delete_task", {"id": UUID})]


async def test_a_denied_guarded_write_never_runs(council):
    out = await govern.submit(govern.GUARDED, {"tool": "delete_task", "arguments": {"id": UUID}}, actor="cli")
    (ap,) = await approval.pending(INSTANCE)
    await approval.resolve(INSTANCE, ap["id"], approved=False, approver=approval.TrustedApprover(actor_id="owner", source="test"))
    assert (await db.get_task(INSTANCE, out.task_id))["estado"] == "rechazada"
    assert council.calls == []


async def test_the_owner_cannot_approve_their_own_channel_label_for_a_guarded_write(council):
    """The guarded action is proposed as lhassa-council, so approval is not a self-approval."""
    out = await govern.submit(govern.GUARDED, {"tool": "delete_task", "arguments": {}}, actor="telegram")
    row = await db.get_task(INSTANCE, out.task_id)
    assert row["origen_actor"] == govern.PROPOSER


async def test_a_guarded_tool_never_runs_without_approval_even_if_run_directly(council):
    out = await govern.submit(govern.GUARDED, {"tool": "delete_task", "arguments": {}}, actor="cli")
    from lhassa.core.dispatch import run_task_now

    assert await run_task_now(INSTANCE, out.task_id, "council_guarded") is False  # still esperando_aprobacion
    assert council.calls == []


async def test_policy_rows_in_the_allowlist():
    assert ALLOWLIST["council_capture"].requires_approval is False
    assert ALLOWLIST["council_complete_task"].requires_approval is False
    assert ALLOWLIST["council_reminders"].requires_approval is False
    assert ALLOWLIST["council_guarded"].requires_approval is True


async def test_world_derived_content_cannot_write_to_council_silently(council):
    """A MUNDO origin (a web page, an email) is parked by the trust rule, even for a low-risk write."""
    from lhassa.core.dispatch import mint_task
    from lhassa.security.trust import Origin, TrustLevel

    await db.init_db()
    task_id, estado = await mint_task(
        INSTANCE, "council_capture", "council", {"kind": "task", "title": "x"},
        origin=Origin(TrustLevel.MUNDO, actor_id="web"),
    )
    assert estado == "esperando_aprobacion"
    assert council.calls == []


def test_action_for():
    assert govern.action_for("create_task") == govern.CAPTURE
    assert govern.action_for("create_note") == govern.CAPTURE
    assert govern.action_for("update_task_status") == govern.COMPLETE
    assert govern.action_for("delete_task") == govern.GUARDED
    assert govern.action_for("anything_else") == govern.GUARDED
