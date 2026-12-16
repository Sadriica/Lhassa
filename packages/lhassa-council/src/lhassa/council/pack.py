# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pack entry point for Council (``lhassa.plugins`` -> ``council``).

Importing this module registers the pack and everything it plugs in: the
``council_capture`` / ``council_complete_task`` / ``council_guarded`` /
``council_reminders`` actions and their allowlist rows, the Council lines of the
digest, the Waybar block, the ``/council`` chat command, the Telegram capture hook
("add task ...") and ``lhassa council``. The pack owns no tables. The access token
is not configuration: it lives in the secret store (``lhassa council connect``).
"""

from __future__ import annotations

from lhassa.extensions import register_cli_app, register_pack

register_pack(
    "council",
    "Council: today's tasks, events and focus, governed capture of tasks and notes, circle reminders",
    module=__name__,
)


def _cli_app():
    from lhassa.council.surfaces.cli import council_app

    return council_app


register_cli_app("council", _cli_app)

from lhassa.council.surfaces.wiring import register as _register_surfaces  # noqa: E402

_register_surfaces()
