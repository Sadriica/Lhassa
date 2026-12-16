# SPDX-License-Identifier: AGPL-3.0-or-later
"""The write side: actions that change Council, each one governed and audited.

Three deterministic actions (plain ``(params) -> str``, never raising), each with
its own row in the allowlist (see ``surfaces/wiring.py``):

* ``council_capture``       : create a task or a note. Low risk, allowed by policy.
* ``council_complete_task`` : mark a task done or open. Low risk, allowed by policy.
* ``council_guarded``       : any other Council tool (finance writes, deletions,
  anything not in the policy table). Its allowlist row requires approval, so a
  task for it parks in the approvals queue and runs only after the owner approves.

They are not called directly by a surface: :mod:`lhassa.council.govern` mints a
signed task for them, which is what puts them behind the allowlist, the approval
frontier and the episode log. Each action also re-checks :func:`policy.classify`,
so a task minted with the wrong action name cannot widen what it may do, and every
outcome (success or refusal) is written to the Council history.
"""

from __future__ import annotations

import re
from typing import Any

from lhassa.council import history, policy
from lhassa.council.client import CouncilClient, CouncilError

#: Every failure result carries this marker, so a surface can tell it from success.
FAILED = "failed"
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_UUID = re.compile(r"^[0-9a-fA-F-]{36}$")


def make_client() -> CouncilClient:
    """The client the actions use; tests replace this with a fake-backed one."""
    return CouncilClient()


def _short_id(value: Any) -> str:
    return str(value or "")[:8]


def _via(params: dict) -> str:
    return str(params.get("via") or "cli")[:20]


def _corr(params: dict) -> str:
    """The correlation id :mod:`lhassa.council.govern` stamps on the task, so a
    history line and the episode of the same governed run can be matched."""
    return str(params.get("corr") or "")[:40]


def _fail(action: str, tool: str, params: dict, kind: str, message: str, *, title: str = "") -> str:
    history.record_write(tool, via=_via(params), ok=False, title=title, corr=_corr(params), error=kind)
    return f"{action}: {FAILED} ({kind}), {message}"


def _build_capture(params: dict) -> "tuple[str, dict, str] | str":
    """``(tool, arguments, title)`` for a capture, or an error message."""
    kind = str(params.get("kind") or "task").strip().lower()
    title = " ".join(str(params.get("title") or "").split())
    if kind == "task":
        if not 1 <= len(title) <= 200:
            return "a task needs a title of 1 to 200 characters"
        args: dict[str, Any] = {"title": title}
        description = str(params.get("description") or "").strip()
        if description:
            args["description"] = description[:5000]
        due = str(params.get("due") or "").strip()
        if due:
            if not _DATE.match(due):
                return "the due date must be YYYY-MM-DD"
            args["dueDate"] = due
        if params.get("priority") not in (None, ""):
            try:
                priority = int(params["priority"])
            except (TypeError, ValueError):
                return "the priority must be a number from 1 to 10"
            if not 1 <= priority <= 10:
                return "the priority must be a number from 1 to 10"
            args["priority"] = priority
        return "create_task", args, title
    if kind == "note":
        content = str(params.get("content") or "")
        if not 1 <= len(title) <= 255:
            return "a note needs a title of 1 to 255 characters"
        if len(content) > 50000:
            return "a note body is limited to 50000 characters"
        args = {"title": title, "content": content}
        tags = params.get("tags")
        if isinstance(tags, list):
            args["tags"] = [str(t).strip()[:100] for t in tags if str(t).strip()][:20]
        return "create_note", args, title
    return "kind must be task or note"


async def council_capture(params: dict) -> str:
    """Create a task or a note in Council.

    params: ``kind`` (task | note), ``title``; task: ``description``, ``due``
    (YYYY-MM-DD), ``priority`` (1 to 10); note: ``content``, ``tags``; ``via``
    (the surface it came from). Never raises.
    """
    params = params if isinstance(params, dict) else {}
    try:
        built = _build_capture(params)
        if isinstance(built, str):
            return _fail("council_capture", "capture", params, "invalid", built)
        tool, args, title = built
        if policy.classify(tool) != "write":  # defence in depth: the table must agree
            return _fail("council_capture", tool, params, "policy", f"policy does not allow {tool} here", title=title)
        data = await make_client().call(tool, args)
        item = data.get("task") or data.get("note") or {}
        cid = str(item.get("id") or "")
        history.record_write(tool, via=_via(params), ok=True, council_id=cid, title=title,
                             corr=_corr(params))
        noun = "task" if tool == "create_task" else "note"
        return f'council_capture: {noun} "{title[:60]}" saved to Council ({_short_id(cid)})'
    except CouncilError as exc:
        return _fail("council_capture", "capture", params, exc.kind, _explain(exc))
    except Exception as exc:  # an action never raises
        return _fail("council_capture", "capture", params, "error", f"error: {type(exc).__name__}")


async def council_complete_task(params: dict) -> str:
    """Mark a Council task done or open. params: ``id`` (uuid), ``status`` (done | open), ``via``."""
    params = params if isinstance(params, dict) else {}
    tool = "update_task_status"
    try:
        task_id = str(params.get("id") or "").strip()
        status = str(params.get("status") or "done").strip().lower()
        if not _UUID.match(task_id):
            return _fail("council_complete_task", tool, params, "invalid", "that is not a Council task id")
        if status not in ("done", "open"):
            return _fail("council_complete_task", tool, params, "invalid", "status must be done or open")
        if policy.classify(tool) != "write":
            return _fail("council_complete_task", tool, params, "policy", "policy does not allow this")
        data = await make_client().call(tool, {"id": task_id, "status": status})
        item = data.get("task") or {}
        title = str(item.get("title") or "")
        history.record_write(tool, via=_via(params), ok=True, council_id=task_id, title=title,
                             corr=_corr(params))
        return f"council_complete_task: task \"{title[:60]}\" is {item.get('status') or status}"
    except CouncilError as exc:
        return _fail("council_complete_task", tool, params, exc.kind, _explain(exc))
    except Exception as exc:
        return _fail("council_complete_task", tool, params, "error", f"error: {type(exc).__name__}")


async def council_guarded(params: dict) -> str:
    """Run a guarded Council tool (finance write, deletion, unknown tool).

    Reached only through an approved task: this action's allowlist row requires
    approval. params: ``tool``, ``arguments`` (object), ``via``. A tool the policy
    classes as read or low-risk write is refused here, so this door cannot be used
    to skip the lighter actions' own validation. Never raises.
    """
    params = params if isinstance(params, dict) else {}
    tool = str(params.get("tool") or "").strip()
    try:
        if not re.match(r"^[A-Za-z0-9_.-]{1,64}$", tool):
            return _fail("council_guarded", "guarded", params, "invalid", "that is not a tool name")
        if policy.classify(tool) != "guarded":
            return _fail("council_guarded", tool, params, "policy", f"{tool} is not a guarded tool; use its own action")
        arguments = params.get("arguments")
        data = await make_client().call(tool, arguments if isinstance(arguments, dict) else {})
        history.record_write(tool, via=_via(params), ok=True, council_id=str(data.get("id") or ""),
                             corr=_corr(params), approved=True)
        return f"council_guarded: {tool} done with your approval"
    except CouncilError as exc:
        return _fail("council_guarded", tool or "guarded", params, exc.kind, _explain(exc))
    except Exception as exc:
        return _fail("council_guarded", tool or "guarded", params, "error", f"error: {type(exc).__name__}")


def _explain(exc: CouncilError) -> str:
    if exc.kind == CouncilError.NOT_CONNECTED:
        return "Council is not connected; run `lhassa council connect`"
    if exc.kind == CouncilError.SCOPE:
        return f"the token lacks a scope for this ({exc}); create a new one with the right scopes"
    return str(exc)
