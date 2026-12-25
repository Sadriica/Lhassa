# SPDX-License-Identifier: AGPL-3.0-or-later
"""The desktop toast of the power advisor: Lhassa's own notify channel, from the CLI surface.

Only ``observe/surfaces/`` may import a shell (``lhassa.notify`` is one), so the sender is
built here and injected into ``SystemEffects`` by ``lhassa observe run``.
"""

from __future__ import annotations

import asyncio


def send_desktop(text: str) -> bool:
    """One critical desktop toast through the ``desktop`` notify channel; never raises."""
    try:
        from lhassa.notify.desktop import DesktopChannel

        return bool(asyncio.run(DesktopChannel().send(text, level="critical")))
    except Exception:
        return False
