# SPDX-License-Identifier: AGPL-3.0-or-later
"""The one way a surface changes Council: through Lhassa's governance.

:func:`submit` mints a signed task for a Council write action
(:func:`lhassa.core.dispatch.mint_task`), so the write meets the same frontier as
every other action: the allowlist row, the approval queue, the signature check
and an episode in the log. What happens next depends on the policy:

* a low-risk write (create a task or a note, mark one done) has no approval flag,
  so it is minted ``pendiente`` and run at once (:func:`run_task_now`);
* a guarded write (finance, deletion, an unknown tool) is minted
  ``esperando_aprobacion`` and an approval is parked. Nothing runs until the owner
  approves it in the approvals queue (``lhassa approvals``, ``/approvals``,
  the dashboard); the heartbeat then runs it.

The result is a :class:`Outcome` the surface turns into one reply in Lhassa's
voice. The origin of a low-risk write is ``HUMANO``: the owner typed it (CLI, or their
own Telegram chat). The origin of a guarded write is Lhassa itself
(``INTERNO``, actor ``lhassa-council``) on purpose: Lhassa's approvals flow keeps
separation of duties for anything that needs approval, so an approval proposed
under the owner's own channel label could never be approved by the owner. Here
Lhassa proposes the concrete change and the owner approves it. Anything derived
from the world would have to be ``MUNDO`` and would be parked by the trust rule
regardless.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Optional

from lhassa.council import policy
from lhassa.council.writes import FAILED
from lhassa.security.trust import Origin, TrustLevel

CAPTURE = "council_capture"
COMPLETE = "council_complete_task"
GUARDED = "council_guarded"
#: The actor Lhassa proposes guarded writes as (never one of the owner's channel labels).
PROPOSER = "lhassa-council"


@dataclass
class Outcome:
    state: str            # "done" | "parked" | "failed"
    message: str          # the action's own result line, or the parking notice
    task_id: str = ""


def _instance_id(config) -> str:
    return str(getattr(config, "instance_id", "") or "inst_personal")


def action_for(tool: str) -> str:
    """Which action carries ``tool``: guarded unless the policy calls it a low-risk write."""
    if tool == "create_task" or tool == "create_note":
        return CAPTURE
    if tool == "update_task_status":
        return COMPLETE
    return GUARDED


async def submit(action: str, params: dict, *, actor: str = "cli", config=None, objetivo: str = "council") -> Outcome:
    """Mint, and when allowed run, one Council write. Never raises."""
    from lhassa.core import db
    from lhassa.core.dispatch import mint_task, run_task_now

    if config is None:
        from lhassa.config import Config as config
    instance_id = _instance_id(config)
    body = {**params, "via": actor, "corr": uuid.uuid4().hex[:12]}
    try:
        await db.init_db()
        origin = (
            Origin(TrustLevel.INTERNO, actor_id=PROPOSER)
            if action == GUARDED
            else Origin(TrustLevel.HUMANO, actor_id=actor)
        )
        task_id, estado = await mint_task(instance_id, action, objetivo, body, origin=origin)
        if not task_id:
            return Outcome("failed", f"I could not queue that: {estado}")
        if estado == "esperando_aprobacion":
            return Outcome("parked", "waiting for your approval", task_id)
        ran = await run_task_now(instance_id, task_id, action, body, despertar_por=f"council:{actor}")
        if not ran:
            return Outcome("failed", "I queued it but could not run it just now; the heartbeat will retry", task_id)
        result = await _last_result(instance_id, action)
        return Outcome("done" if result_ok(result) else "failed", result, task_id)
    except Exception as exc:
        return Outcome("failed", f"I could not do that: {type(exc).__name__}")


async def _last_result(instance_id: str, action: str) -> str:
    """The result line of the episode ``run_task_now`` just wrote for ``action``."""
    from lhassa.core import db

    try:
        for ep in await db.load_recent_episodes(instance_id, 8):
            if ep.get("accion") == action and ep.get("resultado"):
                return str(ep["resultado"])
    except Exception:
        pass
    return f"{action}: done"


def result_ok(message: str) -> bool:
    """Whether an action's result line reports success (failures say so in words)."""
    return f": {FAILED} (" not in (message or "")


def guarded_params(tool: str, arguments: Optional[dict]) -> dict:
    """Params for ``council_guarded``; the tool must classify as guarded."""
    if policy.classify(tool) != "guarded":
        raise ValueError(f"{tool} is not a guarded tool")
    return {"tool": tool, "arguments": arguments or {}}
