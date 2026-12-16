# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chat capture: "add task ..." and "add note ..." from Telegram land in Council.

Registered as an inbound text hook (:mod:`lhassa.notify.inbound_hooks`), which runs
before the brain is asked. It handles a message only when Council is connected AND
the message starts with a clear capture phrase (:mod:`lhassa.council.capture`);
anything else falls through untouched, so ordinary conversation is never swallowed.
The write itself goes through :func:`lhassa.council.govern.submit`.
"""

from __future__ import annotations

from loguru import logger

from lhassa.council import capture, govern, voice
from lhassa.council.client import connected


async def capture_reply(text: str, config) -> "str | None":
    """The reply to a capture sentence, or ``None`` when ``text`` is not one.

    Shared by the Telegram hook and the ``/council`` command.
    """
    cap = capture.parse(text)
    if cap is None:
        return None
    es = cap.spanish
    if not connected():
        return voice.not_connected(config, es=es)
    params = {"kind": cap.kind, "title": cap.title}
    if cap.kind == "task" and cap.due:
        params["due"] = cap.due
    if cap.kind == "note":
        params["content"] = cap.content
    out = await govern.submit(govern.CAPTURE, params, actor="telegram", config=config)
    if out.state == "done":
        return voice.captured(cap.kind, cap.title, config, es=es)
    if out.state == "parked":
        return voice.parked(f"Adding the {cap.kind} \"{cap.title[:60]}\" to Council needs it", config, es=es)
    return voice.failed(voice.reason_of(out.message), config, es=es)


async def on_text(text: str, *, config, chat_id: str = "", reply=None) -> bool:
    """Inbound hook: capture a task or note. ``True`` when the message was handled."""
    try:
        if not connected() or capture.parse(text) is None:
            return False
        answer = await capture_reply(text, config)
        if answer is None:
            return False
        if reply is not None:
            await reply(answer)
        return True
    except Exception as exc:  # a broken hook never takes the door down
        logger.warning(f"[council] capture hook failed: {type(exc).__name__}")
        return False
