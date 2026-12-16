# SPDX-License-Identifier: AGPL-3.0-or-later
"""What Lhassa may do to Council without asking, and what it must ask about.

Three classes, decided by the tool's name alone (deterministic, no model):

* ``read``    : changes nothing. Allowed; every one is recorded in the history.
* ``write``   : a low-risk, non-destructive write (create a task or a note, mark a
  task done or open). Allowed by policy; every one is audited in the history.
* ``guarded`` : anything else, and always finance writes and deletions. It runs
  only after the owner approves it through Lhassa's approvals flow.

The tool tables mirror Council's own catalog (``apps/api/src/mcp/mcp-tools.ts``,
``docs/api/mcp.md``). An unknown tool is ``guarded``, never ``write``: a Council
that gains a new tool cannot give Lhassa a new silent power by shipping it.
"""

from __future__ import annotations

import re

READ_TOOLS = frozenset({
    "today_overview", "list_tasks", "list_events", "search_notes", "get_note",
    # Circles: Council 0.12.1 and later, behind the circles:read scope.
    "list_circles",
})
WRITE_TOOLS = frozenset({"create_task", "create_note", "update_task_status"})

# Words that make a tool guarded whatever its table entry says: money and removal.
_GUARDED_WORDS = re.compile(
    r"(delete|remove|purge|erase|destroy|drop|revoke|finance|transaction|budget|expense|income|payment|transfer|account)",
    re.IGNORECASE,
)

#: Scopes each tool needs (Council's ``docs/api/tokens.md``). ``any`` = one of them is enough.
TOOL_SCOPES: dict[str, tuple[str, ...]] = {
    "today_overview": ("tasks:read", "events:read"),
    "list_tasks": ("tasks:read",),
    "list_events": ("events:read",),
    "search_notes": ("notes:read",),
    "get_note": ("notes:read",),
    "create_task": ("tasks:write",),
    "update_task_status": ("tasks:write",),
    "create_note": ("notes:write",),
    "list_circles": ("circles:read",),
}

#: What `lhassa council connect` asks the owner to tick when creating the token.
REQUIRED_SCOPES = ("tasks:read", "events:read", "tasks:write", "notes:write")
OPTIONAL_SCOPES = ("notes:read", "circles:read")


def classify(tool: str) -> str:
    """``read``, ``write`` or ``guarded`` for a Council tool name."""
    name = (tool or "").strip()
    if not name or _GUARDED_WORDS.search(name):
        return "guarded"
    if name in READ_TOOLS:
        return "read"
    if name in WRITE_TOOLS:
        return "write"
    return "guarded"


def missing_scopes(granted: "list[str] | tuple[str, ...]", wanted=REQUIRED_SCOPES) -> list[str]:
    """The scopes in ``wanted`` that ``granted`` does not hold."""
    have = set(granted or ())
    return [s for s in wanted if s not in have]
