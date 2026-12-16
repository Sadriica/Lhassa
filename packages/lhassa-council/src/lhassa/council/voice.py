# SPDX-License-Identifier: AGPL-3.0-or-later
"""Council's replies in Lhassa's voice (first person, ``Done: `` / ``Listo: ``).

The leads come from :func:`lhassa.persona.lead_phrases`, the one table the whole
notification layer draws from, so the Council pack never invents its own wording
for "done" or "waiting on your word". English by default; Spanish when the owner's
``digest_language`` says so or the sentence they sent was Spanish.
"""

from __future__ import annotations

from lhassa import persona


def spanish(config, hint: bool = False) -> bool:
    lang = (getattr(config, "digest_language", "") or "").strip().lower()
    return hint or lang.startswith("es") or lang.startswith("spanish")


def lead(kind: str, config=None, *, es: bool = False) -> str:
    return persona.lead_phrases("es" if spanish(config, es) else "en")[kind]


def reason_of(result: str) -> str:
    """The human reason inside a failed action result (``action: failed (kind), reason``)."""
    _, _, tail = (result or "").partition(": failed (")
    _, _, reason = tail.partition("), ")
    return (reason or result or "").strip()


def captured(kind: str, title: str, config=None, *, es: bool = False) -> str:
    title = title[:80]
    if spanish(config, es):
        noun = "la tarea" if kind == "task" else "la nota"
        return f"{lead('action-result', config, es=True)}añadí {noun} \"{title}\" a Council."
    return f"{lead('action-result', config)}I added the {kind} \"{title}\" to Council."


def failed(reason: str, config=None, *, es: bool = False) -> str:
    if spanish(config, es):
        return f"No pude hacerlo en Council: {reason}."
    return f"I could not do that in Council: {reason}."


def parked(what: str, config=None, *, es: bool = False) -> str:
    if spanish(config, es):
        return f"{lead('approval', config, es=True)}{what}. Lo dejé en tus aprobaciones."
    return f"{lead('approval', config)}{what}. I parked it in your approvals."


def not_connected(config=None, *, es: bool = False) -> str:
    if spanish(config, es):
        return "Council aún no está conectado. Ejecuta `lhassa council connect`."
    return "Council is not connected yet. Run `lhassa council connect`."
