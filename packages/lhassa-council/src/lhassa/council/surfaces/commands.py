# SPDX-License-Identifier: AGPL-3.0-or-later
"""The ``/council`` chat command.

    /council                 today's tasks, events and focus
    /council task <text>     add a task   (a trailing "tomorrow" or "due 2026-12-20" sets the day)
    /council note <text>     add a note   ("Title: body")
    /council done <id>       mark a task done (the first characters of its id)
    /council status          whether Council is connected

Connecting needs a token pasted into a terminal, so it is never done over chat
(a token typed into a chat would sit in the chat history): `/council status`
points the owner at ``lhassa council connect``.
"""

from __future__ import annotations

from loguru import logger

from lhassa.council import govern, reads, voice
from lhassa.council.client import CouncilError, connected
from lhassa.council.surfaces import hooks
from lhassa.notify.commands._registry import register_command
from lhassa.notify.commands._shared import _config, _oops

_USAGE = (
    "Usage: /council; today's tasks, events and focus.\n"
    "       /council task <text>; add a task.\n"
    "       /council note <title: body>; add a note.\n"
    "       /council done <id>; mark a task done.\n"
    "       /council status; is Council connected?"
)


@register_command("council")
async def _cmd_council(args: str, *, config=None) -> str:
    try:
        cfg = _config(config)
        text = (args or "").strip()
        head, _, rest = text.partition(" ")
        head, rest = head.lower(), rest.strip()
        if head == "help":
            return _USAGE
        if head == "status":
            if connected():
                return f"{voice.lead('action-result', cfg)}Council is connected."
            return voice.not_connected(cfg)
        if not connected():
            return voice.not_connected(cfg)
        if head in ("task", "note"):
            if not rest:
                return _USAGE
            reply = await hooks.capture_reply(f"add {head} {rest}", cfg)
            return reply or _USAGE
        if head == "done":
            return await _done(rest, cfg)
        if head in ("", "today"):
            snap = await reads.today(cfg, via="chat")
            if snap is None:
                return voice.failed("I could not read today from there", cfg)
            lines = reads.digest_lines(snap, cfg)
            if snap.tasks:
                lines += ["Ids for /council done:", *reads.task_listing(snap)]
            return "\n".join(lines) if lines else "Council has nothing for today."
        return _USAGE
    except Exception as exc:
        logger.warning(f"commands: /council failed: {type(exc).__name__}")
        return _oops("reach Council")


async def _done(prefix: str, cfg) -> str:
    if not prefix:
        return _USAGE
    try:
        found = await reads.find_task(prefix, cfg, via="chat")
    except CouncilError as exc:
        return voice.failed(str(exc), cfg)
    if found is None:
        return voice.failed("no open task starts with that id", cfg)
    if isinstance(found, list):
        return voice.failed("that id matches more than one task; use more characters", cfg)
    out = await govern.submit(govern.COMPLETE, {"id": found["id"], "status": "done"}, actor="telegram", config=cfg)
    if out.state == "done":
        return f"{voice.lead('action-result', cfg)}I marked \"{str(found.get('title'))[:60]}\" done in Council."
    return voice.failed(voice.reason_of(out.message), cfg)
