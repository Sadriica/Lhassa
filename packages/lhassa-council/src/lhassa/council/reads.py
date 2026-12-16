# SPDX-License-Identifier: AGPL-3.0-or-later
"""The read side: today's tasks, events and focus from Council.

One ``today_overview`` call gives the open tasks due today or overdue, the inbox
count and today's events; :func:`today` wraps it with a short cache (the digest and
the Waybar block both ask, and Waybar refreshes every 15 seconds) and records every
real fetch in the history. A cache hit calls nothing and records nothing, because
nothing was read.

Failures never propagate to a surface: an unconnected Council or an unreachable
one yields ``None`` / no lines, and the digest and the widget simply omit Council.

The digest lines speak in Lhassa's first person. Task and event titles are the
owner's own words and are shown only in the digest (a private channel), never in
the Waybar block, which carries numbers and one HH:MM.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from loguru import logger

from lhassa.council import history
from lhassa.council.client import CouncilClient, CouncilError, connected

_LIST_CAP = 3
_cache: dict[str, tuple[float, "Today"]] = {}
#: After a failed fetch, wait this long before trying again (Waybar asks every 15 s).
_BACKOFF_S = 60.0
_failed_at: dict[str, float] = {}


@dataclass
class Today:
    """What Council says about today, already trimmed."""

    date: str = ""
    time_zone: str = ""
    tasks: list[dict] = field(default_factory=list)       # {id, title, overdue, priority}
    events: list[dict] = field(default_factory=list)      # {id, title, startAt}
    inbox: int = 0
    has_tasks: bool = False                                # the token holds tasks:read
    has_events: bool = False                               # the token holds events:read

    @property
    def focus(self) -> Optional[dict]:
        """The one task to start with: highest priority, overdue first on a tie."""
        if not self.tasks:
            return None
        return sorted(
            self.tasks,
            key=lambda t: (-int(t.get("priority") or 0), not t.get("overdue"), str(t.get("dueDate") or "")),
        )[0]


def clear_cache() -> None:
    _cache.clear()
    _failed_at.clear()


def _parse(data: dict) -> Today:
    tasks = data.get("tasksDue")
    events = data.get("events")
    return Today(
        date=str(data.get("date") or ""),
        time_zone=str(data.get("timeZone") or ""),
        tasks=[t for t in tasks if isinstance(t, dict)] if isinstance(tasks, list) else [],
        events=[e for e in events if isinstance(e, dict)] if isinstance(events, list) else [],
        inbox=int(data.get("inboxCount") or 0) if isinstance(data.get("inboxCount"), (int, float)) else 0,
        has_tasks=isinstance(tasks, list),
        has_events=isinstance(events, list),
    )


async def today(config=None, *, via: str = "cli", force: bool = False, client: Optional[CouncilClient] = None) -> Optional[Today]:
    """Today's overview, from the cache or one ``today_overview`` call. ``None`` when unavailable."""
    if not connected():
        return None
    from lhassa.config import Config

    cfg = config or Config
    key = str(getattr(cfg, "council_url", ""))
    ttl = float(getattr(cfg, "council_cache_ttl", 600.0) or 0.0)
    hit = _cache.get(key)
    now = time.monotonic()
    if hit is not None and not force and now - hit[0] < ttl:
        return hit[1]
    if not force and now - _failed_at.get(key, -_BACKOFF_S) < _BACKOFF_S:
        return hit[1] if hit is not None else None
    try:
        data = await (client or CouncilClient(cfg)).call("today_overview", {})
    except CouncilError as exc:
        _failed_at[key] = time.monotonic()
        history.record_read("today_overview", via=via, ok=False, error=exc.kind, config=cfg)
        logger.debug(f"[council] today unavailable: {exc}")
        return hit[1] if hit is not None and not force else None
    snap = _parse(data)
    history.record_read(
        "today_overview", via=via, ok=True,
        counts={"tasks": len(snap.tasks), "events": len(snap.events), "inbox": snap.inbox}, config=cfg,
    )
    _cache[key] = (time.monotonic(), snap)
    _failed_at.pop(key, None)
    return snap


def _local_hhmm(iso: str, tz_name: str) -> str:
    """HH:MM of an ISO instant in Council's reported time zone, else the machine's."""
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        try:
            from zoneinfo import ZoneInfo

            return dt.astimezone(ZoneInfo(tz_name)).strftime("%H:%M") if tz_name else dt.astimezone().strftime("%H:%M")
        except Exception:
            return dt.astimezone().strftime("%H:%M")
    except (ValueError, TypeError):
        return ""


def _is_spanish(config) -> bool:
    lang = (getattr(config, "digest_language", "") or "").strip().lower()
    return lang.startswith("es") or lang.startswith("spanish")


def _short(text: str, n: int = 60) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def digest_lines(snap: Today, config=None) -> list[str]:
    """The Council block of the digest (tasks, events, focus). Never raises."""
    es = _is_spanish(config)
    lines: list[str] = []
    if snap.has_tasks:
        n = len(snap.tasks)
        if n == 0:
            lines.append("📋 Council: no tasks due today." if not es else "📋 Council: no hay tareas para hoy.")
        else:
            names = ", ".join(_short(t.get("title")) for t in snap.tasks[:_LIST_CAP])
            more = f" …+{n - _LIST_CAP}" if n > _LIST_CAP else ""
            over = sum(1 for t in snap.tasks if t.get("overdue"))
            tail = (f" ({over} overdue)" if over else "") if not es else (f" ({over} atrasadas)" if over else "")
            head = f"📋 Council: {n} task(s) due today{tail}: " if not es else f"📋 Council: {n} tarea(s) para hoy{tail}: "
            lines.append(head + names + more + ".")
        focus = snap.focus
        if focus:
            lines.append(("   Focus: " if not es else "   Foco: ") + _short(focus.get("title")))
        if snap.inbox:
            lines.append((f"   {snap.inbox} in your inbox." if not es else f"   {snap.inbox} en tu bandeja."))
    if snap.has_events:
        if not snap.events:
            lines.append("🗓️ Council: no events today." if not es else "🗓️ Council: sin eventos hoy.")
        else:
            parts = []
            for e in snap.events[:_LIST_CAP]:
                at = _local_hhmm(e.get("startAt"), snap.time_zone)
                parts.append(f"{at} {_short(e.get('title'), 40)}".strip())
            more = f" …+{len(snap.events) - _LIST_CAP}" if len(snap.events) > _LIST_CAP else ""
            lines.append((f"🗓️ Council: {len(snap.events)} event(s) today: " if not es else f"🗓️ Council: {len(snap.events)} evento(s) hoy: ") + "; ".join(parts) + more + ".")
    return lines


def task_listing(snap: Today) -> list[str]:
    """``<8-char id>  <title>`` per due task, so a task can be named in ``done <id>``."""
    return [f"  {str(t.get('id') or '')[:8]}  {_short(t.get('title'), 70)}" for t in snap.tasks[:10]]


async def digest_section(config, instance_id: str, slot: str) -> list[str]:
    """The registered digest section: today's Council lines plus circle reminders."""
    if not connected() or not getattr(config, "council_digest", True):
        return []
    lines: list[str] = []
    try:
        snap = await today(config, via="digest")
        if snap is not None:
            lines.extend(digest_lines(snap, config))
        from lhassa.council import circles

        lines.extend(await circles.digest_lines(config, via="digest"))
    except Exception as exc:  # a section never breaks the digest
        logger.debug(f"[council] digest section failed: {exc}")
    return lines


def waybar_block(snap: Today, *, now: Optional[datetime] = None) -> dict[str, Any]:
    """Numbers only: ``tasks_due``, the next event's HH:MM, events still ahead."""
    block: dict[str, Any] = {}
    if snap.has_tasks:
        block["tasks_due"] = len(snap.tasks)
    if snap.has_events:
        now = now or datetime.now().astimezone()
        upcoming = []
        for e in snap.events:
            try:
                start = datetime.fromisoformat(str(e.get("startAt")).replace("Z", "+00:00"))
            except (ValueError, TypeError):
                continue
            if start >= now:
                upcoming.append(start)
        upcoming.sort()
        block["events_left"] = len(upcoming)
        if upcoming:
            block["next_event"] = _local_hhmm(upcoming[0].isoformat(), snap.time_zone)
    return block


async def waybar_section() -> Optional[dict]:
    """The registered Waybar block, from the cache; ``None`` when not connected."""
    from lhassa.config import Config

    if not connected():
        return None
    snap = await today(Config, via="waybar")
    return waybar_block(snap) if snap is not None else None


async def find_task(prefix: str, config=None, *, via: str = "cli", client: Optional[CouncilClient] = None) -> "dict | list[dict] | None":
    """The open task whose id starts with ``prefix``.

    A single dict for a unique match, a list for an ambiguous one, ``None`` for no
    match. Raises :class:`CouncilError` when Council cannot be read. One
    ``list_tasks`` read, recorded in the history.
    """
    from lhassa.config import Config

    cfg = config or Config
    prefix = (prefix or "").strip().lower()
    if len(prefix) < 4:
        return None
    try:
        data = await (client or CouncilClient(cfg)).call("list_tasks", {"status": "open", "limit": 50})
    except CouncilError as exc:
        history.record_read("list_tasks", via=via, ok=False, error=exc.kind, config=cfg)
        raise
    rows = [t for t in data.get("tasks") or [] if isinstance(t, dict)]
    history.record_read("list_tasks", via=via, ok=True, counts={"tasks": len(rows)}, config=cfg)
    hits = [t for t in rows if str(t.get("id") or "").lower().startswith(prefix)]
    if not hits:
        return None
    return hits[0] if len(hits) == 1 else hits
