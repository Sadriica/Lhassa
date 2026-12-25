# SPDX-License-Identifier: AGPL-3.0-or-later
"""The hands of the power advisor: the few things it does outside its own head.

``power_advisor.py`` is a pure rule engine and an observer that reads files; it runs
no process and a test enforces that. Everything that touches the outside world for
the thermal protection lives here instead, behind the small :class:`Effects`
interface, so the advisor can be tested with a fake and this module stays easy to
audit:

* :meth:`Effects.cool_supported`: does the installed ``power-mode`` know ``cool``?
  (It reads ``power-mode --help`` once and caches the answer.)
* :meth:`Effects.top_consumers`: the busiest processes right now, read from ``/proc``.
* :meth:`Effects.notify`: one desktop toast through Lhassa's notify channel
  (``notify-send``), in the owner's configured language. The sender is injected by
  ``surfaces/cli.py`` (``surfaces/toast.py``), because only ``surfaces/`` may import a shell.

Nothing here kills a process or edits a file.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Optional, Protocol

SUPPORT_TIMEOUT_S = 5.0

_COOL_IN_USAGE = re.compile(r"\bcool\b", re.IGNORECASE)


Consumer = tuple[str, float]  # (process name, percent of one core)


class Effects(Protocol):
    def cool_supported(self) -> bool: ...

    def top_consumers(self, n: int = 3) -> list[Consumer]: ...

    def notify(self, text: str) -> bool: ...

    def language(self) -> str: ...


class NullEffects:
    """No outside world: ``cool`` is unsupported, so a thermal emergency proposes ``saver``."""

    def cool_supported(self) -> bool:
        return False

    def top_consumers(self, n: int = 3) -> list[Consumer]:
        return []

    def notify(self, text: str) -> bool:
        return False

    def language(self) -> str:
        return "en"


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


def _cpu_ticks(proc_root: str | Path) -> dict[int, tuple[str, int]]:
    """``{pid: (name, utime + stime)}`` from ``/proc/<pid>/stat``; unreadable entries are skipped."""
    out: dict[int, tuple[str, int]] = {}
    try:
        entries = os.listdir(proc_root)
    except OSError:
        return out
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            text = (Path(proc_root) / entry / "stat").read_text(encoding="utf-8", errors="replace")
            lp, rp = text.find("("), text.rfind(")")
            if lp < 0 or rp < lp:
                continue
            fields = text[rp + 2:].split()
            out[int(entry)] = (text[lp + 1:rp], int(fields[11]) + int(fields[12]))
        except (OSError, ValueError, IndexError):
            continue
    return out


def top_cpu_consumers(
    n: int = 3,
    *,
    proc_root: str | Path = "/proc",
    interval_s: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    clk_tck: Optional[int] = None,
) -> list[Consumer]:
    """The ``n`` busiest process names over ``interval_s``, as a percentage of one core.

    Two reads of ``/proc/<pid>/stat`` a moment apart. Processes that share a name (a browser's
    many workers, a parallel build) are added together, because that is the program the owner
    can act on. Only the name is read, never a command line or a path. It reads and kills
    nothing; a process that appears or exits between the reads is ignored.
    """
    tck = clk_tck or os.sysconf("SC_CLK_TCK")
    first, t0 = _cpu_ticks(proc_root), clock()
    sleep(interval_s)
    second, t1 = _cpu_ticks(proc_root), clock()
    elapsed = max(t1 - t0, 1e-3)
    by_name: dict[str, float] = {}
    for pid, (name, ticks) in second.items():
        before = first.get(pid)
        if before is None or before[0] != name:
            continue
        delta = ticks - before[1]
        if delta > 0:
            by_name[name] = by_name.get(name, 0.0) + 100.0 * delta / (tck * elapsed)
    ranked = sorted(by_name.items(), key=lambda kv: (-kv[1], kv[0]))
    return [(name, round(pct, 1)) for name, pct in ranked[: max(0, n)]]


def owner_language() -> str:
    """``es`` or ``en`` (the first two letters of the configured notify/digest language)."""
    try:
        from lhassa.config import Config

        lang = (getattr(Config, "notify_language", "") or getattr(Config, "digest_language", "") or "")
    except Exception:
        lang = ""
    return lang.strip().lower()[:2] or "en"


class SystemEffects:
    """The real thing."""

    def __init__(
        self,
        *,
        run: Callable[..., Any] = subprocess.run,
        which: Callable[[str], Optional[str]] = shutil.which,
        proc_root: str | Path = "/proc",
        send: Optional[Callable[[str], bool]] = None,
        language: Callable[[], str] = owner_language,
    ) -> None:
        self._run, self._which = run, which
        self._proc_root, self._send, self._language = proc_root, send, language
        self._cool: Optional[bool] = None

    def top_consumers(self, n: int = 3) -> list[Consumer]:
        try:
            return top_cpu_consumers(n, proc_root=self._proc_root)
        except Exception:
            return []

    def notify(self, text: str) -> bool:
        """Hand the toast to ``send``; with none (the observers may not import a shell) it is dropped."""
        return bool(self._send(text)) if self._send else False

    def language(self) -> str:
        return self._language()

    def cool_supported(self) -> bool:
        if self._cool is None:  # asked once; a reinstalled power-mode is picked up on restart
            self._cool = detect_cool_support(self._run, self._which)
        return self._cool


# ---- the words ------------------------------------------------------------------------------

def _names(consumers: list[Consumer]) -> str:
    return ", ".join(f"{name} {pct:.0f}%" for name, pct in consumers)


def critical_message(
    lang: str,
    *,
    temp_c: float,
    window_s: float,
    consumers: list[Consumer],
    current: str,
    cool_supported: bool,
) -> str:
    """What Lhassa says when the package holds the critical level (first person, no dashes).

    The first clause ends in a colon so a toast shows it as the headline.
    """
    es = lang == "es"
    t, w = f"{temp_c:.0f}", f"{window_s:.0f}"
    if es:
        parts = [f"El procesador está a {t} C: lleva {w} s así de caliente y me preocupa."]
        if consumers:
            parts.append(f"Lo que más consume ahora: {_names(consumers)} (porcentaje de un núcleo).")
        parts.append("No he detenido nada.")
        if current == "cool":
            parts.append("Ya estás en modo cool.")
        elif cool_supported:
            parts.append("Te sugiero el modo cool: está en el menú de Lhassa.")
        else:
            parts.append("Te sugiero el modo saver; el power-mode instalado aún no tiene modo cool.")
    else:
        parts = [f"The CPU is at {t} C: it has been that hot for {w} s and I am worried."]
        if consumers:
            parts.append(f"The busiest right now: {_names(consumers)} (percent of one core).")
        parts.append("I have not stopped anything.")
        if current == "cool":
            parts.append("You are already in cool mode.")
        elif cool_supported:
            parts.append("I suggest cool mode: it is in the Lhassa menu.")
        else:
            parts.append("I suggest saver mode; the installed power-mode has no cool mode yet.")
    return " ".join(parts)
