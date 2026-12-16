# SPDX-License-Identifier: AGPL-3.0-or-later
"""Circles: birthdays and contact cadence as reminders.

BLOCKED ON COUNCIL. As of Council 0.12.0 the token API has no circles tool and no
circles scope (``docs/api/mcp.md``: only tasks, events and notes; finance and
movement are "reserved"). This module is written for the day Council adds a
read-only ``list_circles`` tool, and until then it degrades to nothing: it asks
Council which tools the token has, and only calls ``list_circles`` when it is
there. The assumed result shape is::

    {"members": [{"name": str, "birthday": "YYYY-MM-DD" | "MM-DD" | null,
                  "cadenceDays": int | null, "lastContactAt": ISO 8601 | null}]}

The date logic below is pure and tested on its own; only :func:`fetch_members`
depends on that assumption, and it ignores any member it cannot read.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional

from loguru import logger

from lhassa.council import history
from lhassa.council.client import CouncilClient, CouncilError, connected

TOOL = "list_circles"
_TOOLS_TTL_S = 3600.0
_tools_cache: dict[str, tuple[float, frozenset[str]]] = {}


@dataclass(frozen=True)
class Member:
    name: str
    birthday: str = ""          # "YYYY-MM-DD" or "MM-DD"
    cadence_days: int = 0
    last_contact: str = ""      # ISO 8601


@dataclass(frozen=True)
class Reminder:
    kind: str                   # "birthday" | "cadence"
    name: str
    key: str                    # stable dedupe key
    text: str
    days: int                   # birthday: days until; cadence: days overdue


def _parse_members(data: dict) -> list[Member]:
    out: list[Member] = []
    for raw in data.get("members") or []:
        if not isinstance(raw, dict) or not str(raw.get("name") or "").strip():
            continue
        cadence = raw.get("cadenceDays")
        out.append(Member(
            name=str(raw["name"]).strip()[:80],
            birthday=str(raw.get("birthday") or "")[:10],
            cadence_days=int(cadence) if isinstance(cadence, (int, float)) and cadence > 0 else 0,
            last_contact=str(raw.get("lastContactAt") or ""),
        ))
    return out


def _month_day(text: str) -> Optional[tuple[int, int]]:
    parts = (text or "").split("-")
    try:
        if len(parts) == 3:
            return int(parts[1]), int(parts[2])
        if len(parts) == 2:
            return int(parts[0]), int(parts[1])
    except ValueError:
        return None
    return None


def _next_birthday(md: tuple[int, int], today: date) -> Optional[date]:
    for year in (today.year, today.year + 1):
        month, day = md
        try:
            candidate = date(year, month, day)
        except ValueError:  # 29 Feb in a common year
            if (month, day) != (2, 29):
                return None
            candidate = date(year, 2, 28)
        if candidate >= today:
            return candidate
    return None


def compute(members: list[Member], today: date, *, birthday_days: int = 7) -> list[Reminder]:
    """Birthdays within ``birthday_days`` and cadences already overdue. Pure."""
    out: list[Reminder] = []
    for m in members:
        md = _month_day(m.birthday)
        if md:
            when = _next_birthday(md, today)
            if when is not None and (when - today).days <= birthday_days:
                away = (when - today).days
                text = (f"It is {m.name}'s birthday today." if away == 0
                        else f"{m.name}'s birthday is {'tomorrow' if away == 1 else f'in {away} days'}.")
                out.append(Reminder("birthday", m.name, f"birthday:{m.name}:{when.isoformat()}", text, away))
        if m.cadence_days and m.last_contact:
            try:
                last = datetime.fromisoformat(m.last_contact.replace("Z", "+00:00")).date()
            except ValueError:
                continue
            over = (today - last).days - m.cadence_days
            if over >= 0:
                out.append(Reminder(
                    "cadence", m.name, f"cadence:{m.name}:{last.isoformat()}",
                    f"You have not been in touch with {m.name} for {(today - last).days} days "
                    f"(you aim for every {m.cadence_days}).", over,
                ))
    out.sort(key=lambda r: (r.kind != "birthday", r.days if r.kind == "birthday" else -r.days))
    return out


def clear_cache() -> None:
    _tools_cache.clear()


async def _has_tool(client: CouncilClient, cfg) -> bool:
    key = str(getattr(cfg, "council_url", ""))
    hit = _tools_cache.get(key)
    if hit is not None and time.monotonic() - hit[0] < _TOOLS_TTL_S:
        return TOOL in hit[1]
    names = frozenset(await client.tool_names())
    _tools_cache[key] = (time.monotonic(), names)
    return TOOL in names


async def fetch_members(config=None, *, via: str = "digest", client: Optional[CouncilClient] = None) -> Optional[list[Member]]:
    """Circle members, or ``None`` when Council does not offer circles to this token."""
    if not connected():
        return None
    from lhassa.config import Config

    cfg = config or Config
    client = client or CouncilClient(cfg)
    try:
        if not await _has_tool(client, cfg):
            return None
        data = await client.call(TOOL, {})
    except CouncilError as exc:
        history.record_read(TOOL, via=via, ok=False, error=exc.kind, config=cfg)
        logger.debug(f"[council] circles unavailable: {exc}")
        return None
    members = _parse_members(data)
    history.record_read(TOOL, via=via, ok=True, counts={"members": len(members)}, config=cfg)
    return members


async def reminders(config=None, *, via: str = "digest", today_: Optional[date] = None, client: Optional[CouncilClient] = None) -> list[Reminder]:
    from lhassa.config import Config

    cfg = config or Config
    members = await fetch_members(cfg, via=via, client=client)
    if not members:
        return []
    return compute(members, today_ or date.today(), birthday_days=int(getattr(cfg, "council_birthday_days", 7) or 7))


async def digest_lines(config=None, *, via: str = "digest") -> list[str]:
    """Up to three reminder lines for the digest; empty when circles are unavailable."""
    found = await reminders(config, via=via)
    return [f"🎂 {r.text}" if r.kind == "birthday" else f"👋 {r.text}" for r in found[:3]]
