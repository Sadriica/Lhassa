# SPDX-License-Identifier: AGPL-3.0-or-later
"""The hands of the power advisor: the few things it does outside its own head.

``power_advisor.py`` is a pure rule engine and an observer that reads files; it runs
no process and a test enforces that. Everything that touches the outside world for
the thermal protection lives here instead, behind the small :class:`Effects`
interface, so the advisor can be tested with a fake and this module stays easy to
audit:

* :meth:`Effects.cool_supported`: does the installed ``power-mode`` know ``cool``?
  (It reads ``power-mode --help`` once and caches the answer.)

Nothing here kills a process or edits a file.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import Any, Callable, Optional, Protocol

SUPPORT_TIMEOUT_S = 5.0

_COOL_IN_USAGE = re.compile(r"\bcool\b", re.IGNORECASE)


class Effects(Protocol):
    def cool_supported(self) -> bool: ...


class NullEffects:
    """No outside world: ``cool`` is unsupported, so a thermal emergency proposes ``saver``."""

    def cool_supported(self) -> bool:
        return False


def detect_cool_support(
    run: Callable[..., Any] = subprocess.run,
    which: Callable[[str], Optional[str]] = shutil.which,
) -> bool:
    """True when ``power-mode --help`` lists a ``cool`` mode. Never raises; absent means no."""
    exe = which("power-mode")
    if not exe:
        return False
    try:
        proc = run([exe, "--help"], capture_output=True, text=True, timeout=SUPPORT_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError):
        return False
    if getattr(proc, "returncode", 1) != 0:
        return False
    return _COOL_IN_USAGE.search(f"{proc.stdout or ''}\n{proc.stderr or ''}") is not None


class SystemEffects:
    """The real thing."""

    def __init__(
        self,
        *,
        run: Callable[..., Any] = subprocess.run,
        which: Callable[[str], Optional[str]] = shutil.which,
    ) -> None:
        self._run, self._which = run, which
        self._cool: Optional[bool] = None

    def cool_supported(self) -> bool:
        if self._cool is None:  # asked once; a reinstalled power-mode is picked up on restart
            self._cool = detect_cool_support(self._run, self._which)
        return self._cool
