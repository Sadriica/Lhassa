# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every Council call, as one line in Lhassa's append-only history.

Reads and writes both land in ``<records_dir>/<instance>/council/<YYYY-MM-DD>.jsonl``
through :class:`lhassa.record.EventLog` (append-only, mode ``0600``, never raises),
the same contract the observers use. A line says what was done and how it went,
never the token and never a body:

* a read records the tool, the caller (``digest``, ``waybar``, ``cli``...) and counts;
* a write records the tool, the Council id it created or changed, the originating
  surface, a correlation id shared with the governed task's episode, and the title cut to 80 characters (the audit needs
  to say *which* task was added; note bodies are never kept);
* a connect or disconnect records the scopes, not the token.

Every string passes the never-keep policy first, fail-closed: a value that names a
withheld path is replaced by ``<withheld>``.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Optional

from loguru import logger

from lhassa.record import WITHHELD, EventLog, withheld_rule_in_text

SOURCE = "council"
TITLE_MAX = 80

_logs: dict[str, tuple[str, EventLog]] = {}


def _records_dir(config=None) -> Path:
    if config is None:
        from lhassa.config import Config as config  # the class carries the knob
    return Path(str(getattr(config, "records_dir", "") or Path.home() / ".lhassa" / "records")).expanduser()


def history_dir(instance_id: str, config=None) -> Path:
    return _records_dir(config) / instance_id / "council"


def _instance(config=None) -> str:
    if config is None:
        from lhassa.config import Config as config
    return str(getattr(config, "instance_id", "") or "inst_personal")


def _clean(fields: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in fields.items():
        if value is None:
            continue
        if isinstance(value, str):
            value = " ".join(value.split())[:TITLE_MAX if key == "title" else 200]
            if withheld_rule_in_text(value):
                value = WITHHELD
        out[key] = value
    return out


def _log_for(instance_id: str, config) -> EventLog:
    day = time.strftime("%Y-%m-%d")
    directory = history_dir(instance_id, config)
    key = str(directory)
    cached = _logs.get(key)
    if cached is not None and cached[0] == day:
        return cached[1]
    if cached is not None:
        cached[1].close()
    log = EventLog(
        directory / f"{day}.jsonl",
        run_id=f"council-{day.replace('-', '')}",
        source=SOURCE,
        fsync_every=1,
    )
    _logs[key] = (day, log)
    return log


def record(kind: str, fields: Optional[dict[str, Any]] = None, *, config=None) -> Optional[dict]:
    """Append one history line of type ``kind``. Never raises; ``None`` on failure."""
    try:
        instance_id = _instance(config)
        return _log_for(instance_id, config).emit({"t": kind, **_clean(fields or {})})
    except Exception as exc:
        logger.debug(f"[council] history write failed: {exc}")
        return None


def record_read(tool: str, *, via: str, ok: bool, counts: Optional[dict] = None, error: str = "", config=None) -> Optional[dict]:
    return record("read", {"tool": tool, "via": via, "ok": ok, "counts": counts or None, "error": error or None}, config=config)


def record_write(
    tool: str, *, via: str, ok: bool, council_id: str = "", title: str = "",
    corr: str = "", approved: bool = False, error: str = "", config=None,
) -> Optional[dict]:
    return record(
        "write",
        {"tool": tool, "via": via, "ok": ok, "council_id": council_id or None, "title": title or None,
         "corr": corr or None, "approved": approved or None, "error": error or None},
        config=config,
    )


def close_all() -> None:
    """Release open files (tests call this between runs)."""
    for _day, log in list(_logs.values()):
        log.close()
    _logs.clear()
