# SPDX-License-Identifier: AGPL-3.0-or-later
"""Parse a plain sentence into a Council capture ("add task ...", "añade tarea ...").

Pure and deterministic, no model: a message is a capture only when it STARTS with a
clear verb phrase, so ordinary chat is never swallowed. English and Spanish.

    add task call the notary tomorrow      -> task, due = tomorrow
    new task: send the report due 2026-12-20
    añade tarea llamar al notario para mañana
    add note ideas: what the circle could do on Saturday   -> note "ideas", body after the colon
    nota: comprar pilas

A trailing due phrase (``due <date>``, ``para <fecha>``, ``today``/``tomorrow``,
``hoy``/``mañana``) becomes the task's due date and is removed from the title.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

def _verb(noun_en: str, noun_es: str) -> "re.Pattern[str]":
    """A verb phrase ("add a task", "añade una tarea") followed by the text, or
    the bare noun followed by a colon ("task: ..."). A bare noun without the colon
    is ordinary chat ("note that ...") and never matches."""
    return re.compile(
        r"^\s*(?:please\s+|por favor\s+)?(?:"
        rf"(?:(?:add|new|create|make)\s+(?:a\s+|an\s+)?{noun_en}|"
        rf"(?:añade|anade|agrega|crea|nueva)\s+(?:una\s+)?{noun_es})\s*[:,-]?\s+"
        rf"|(?:{noun_en}|{noun_es})\s*:\s*"
        r")(?P<rest>.+?)\s*$",
        re.IGNORECASE | re.DOTALL,
    )


_TASK = _verb("task", "tarea")
_NOTE = _verb("note", "nota")
_SPANISH = re.compile(r"^\s*(?:por favor\s+)?(?:añade|anade|agrega|crea|nueva|tarea|nota)\b", re.IGNORECASE)
_DUE = re.compile(
    r"\s+(?:due|para|by|antes del?)\s+(?P<when>\d{4}-\d{2}-\d{2}|today|tomorrow|hoy|mañana|manana)\s*$"
    r"|\s+(?P<bare>today|tomorrow|hoy|mañana|manana)\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Capture:
    kind: str                 # "task" | "note"
    title: str
    content: str = ""
    due: str = ""             # YYYY-MM-DD or ""
    spanish: bool = False


def _resolve_day(word: str, today: date) -> str:
    w = word.lower()
    if w in ("today", "hoy"):
        return today.isoformat()
    if w in ("tomorrow", "mañana", "manana"):
        return (today + timedelta(days=1)).isoformat()
    return word


def parse(text: str, *, today: Optional[date] = None) -> Optional[Capture]:
    """A :class:`Capture`, or ``None`` when ``text`` is not a capture sentence."""
    if not isinstance(text, str) or not text.strip() or text.lstrip().startswith("/"):
        return None
    today = today or date.today()
    spanish = bool(_SPANISH.match(text))
    m = _TASK.match(text)
    if m:
        rest = m.group("rest").strip()
        due = ""
        d = _DUE.search(rest)
        if d:
            due = _resolve_day(d.group("when") or d.group("bare"), today)
            rest = rest[: d.start()].strip()
        if not rest:
            return None
        return Capture("task", rest[:200], due=due, spanish=spanish)
    m = _NOTE.match(text)
    if m:
        rest = m.group("rest").strip()
        if ":" in rest[:120]:
            title, _, body = rest.partition(":")
            title, body = title.strip(), body.strip()
        else:
            title, body = rest[:60].strip(), rest
        if not title:
            return None
        return Capture("note", title[:255], content=body, spanish=spanish)
    return None
