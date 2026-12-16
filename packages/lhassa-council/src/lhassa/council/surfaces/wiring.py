# SPDX-License-Identifier: AGPL-3.0-or-later
"""Plug the Council pack into core's registries. Idempotent.

Called once by :mod:`lhassa.council.pack`. Lives under ``surfaces/`` because it
composes shells (the chat command registry, the inbound hooks, the digest and
Waybar seams).
"""

from __future__ import annotations

_DONE = False


def register() -> None:
    """Register the actions and their policy rows, the digest section, the Waybar
    block, the chat command and the Telegram capture hook."""
    global _DONE
    if _DONE:
        return
    _DONE = True

    from lhassa.council import reads, writes
    from lhassa.council.surfaces import actions
    from lhassa.council.surfaces import commands as _commands  # noqa: F401 (registers /council)
    from lhassa.council.surfaces import hooks
    from lhassa.core.actions import _REGISTRY, register_action, register_precondition
    from lhassa.extensions import register_digest_section, register_waybar_section
    from lhassa.notify.inbound_hooks import register_inbound_hook
    from lhassa.security.allowlist import WILDCARD, ActionSpec, register_action_spec
    from lhassa.security.trust import TrustLevel

    def _reg(name: str, fn) -> None:  # noqa: ANN001
        if _REGISTRY.get_or_none(name) is None:
            register_action(name, fn)

    _reg("council_capture", writes.council_capture)
    _reg("council_complete_task", writes.council_complete_task)
    _reg("council_guarded", writes.council_guarded)
    _reg("council_reminders", actions.council_reminders)
    register_precondition("council_reminders", actions.council_reminders_possible)

    # Policy rows. Deny-by-default holds without them. The low-risk writes (a task,
    # a note, marking a task done) run on the owner's own request; the guarded
    # action (finance, deletions, unknown tools) ALWAYS parks for approval.
    for name, approval in (
        ("council_capture", False),
        ("council_complete_task", False),
        ("council_reminders", False),
        ("council_guarded", True),
    ):
        register_action_spec(
            name,
            ActionSpec(objetivos=WILDCARD, min_trust=TrustLevel.INTERNO, requires_approval=approval),
        )

    register_digest_section("council", reads.digest_section)
    register_waybar_section("council", reads.waybar_section)
    register_inbound_hook("council", on_text=hooks.on_text)
