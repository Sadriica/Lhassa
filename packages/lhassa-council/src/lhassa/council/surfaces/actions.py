# SPDX-License-Identifier: AGPL-3.0-or-later
"""``council_reminders``: deliver circle birthdays and overdue contact as reminders.

A read action: it asks Council for the circles (when the token's tools include
them; see :mod:`lhassa.council.circles`) and delivers each due reminder over the
configured channels through :func:`lhassa.org.deliver.deliver`, the one
sender-of-record seam. Each reminder is delivered once (dedupe by a ``watch_state``
key that names the person and the date). Schedule it with, for example,
``lhassa task add council_reminders --every daily``.

Plain ``(params) -> str``, never raises; a clean no-op when Council is not
connected or offers no circles.
"""

from __future__ import annotations

from loguru import logger

from lhassa.council import circles
from lhassa.council.client import connected

_PREFIX = "council_reminders:sent:"


def council_reminders_possible(params: dict) -> str:
    """Blocked while no token is stored (nothing to read)."""
    return "" if connected() else "Council is not connected (lhassa council connect)"


async def council_reminders(params: dict) -> str:
    try:
        from lhassa.config import Config
        from lhassa.core import db

        if not connected():
            return "council_reminders: Council is not connected"
        cfg = Config()
        instance_id = str(getattr(cfg, "instance_id", "") or "inst_personal")
        found = await circles.reminders(cfg, via="reminders")
        if not found:
            return "council_reminders: 0 reminders due"
        await db.init_db()
        from lhassa.org.deliver import deliver

        sent = 0
        for r in found:
            key = _PREFIX + r.key
            if await db.get_watch_state(instance_id, key):
                continue
            ok, _ = await deliver(text=r.text, kind="reminder", origin_department="", config=cfg)
            if ok:
                sent += 1
                await db.set_watch_state(instance_id, key, "1")
        return f"council_reminders: {len(found)} due, {sent} delivered"
    except Exception as exc:
        logger.warning("council_reminders: error: {}", exc)
        return f"council_reminders: error: {type(exc).__name__}"
