# SPDX-License-Identifier: AGPL-3.0-or-later
"""Council: the owner's life-data hub, seen from Lhassa.

Ships as the ``lhassa-council`` capability pack (``packages/lhassa-council``);
core never imports it. :mod:`lhassa.council.pack` wires it into core's
registries and :mod:`lhassa.council.surfaces` holds its shell slice (the
``lhassa council`` CLI, the ``/council`` chat command, the Telegram capture hook).

What it does, in layers:

  * :mod:`lhassa.council.client`  : one authenticated door to Council (remote MCP
    with ``Authorization: Bearer <token>``, the token read from the secret store;
    ``GET /api/sync/whoami`` for the connection test).
  * :mod:`lhassa.council.policy`  : which Council tool is a read, a low-risk
    write, or a guarded write (finance, deletions) that needs the owner's approval.
  * :mod:`lhassa.council.history` : every call, read or write, as one line in the
    append-only history (``<records_dir>/<instance>/council/<day>.jsonl``).
  * :mod:`lhassa.council.reads`   : today's tasks, events and focus, the digest
    lines and the Waybar block, with a short cache.
  * :mod:`lhassa.council.circles` : birthdays and cadence as reminders.
  * :mod:`lhassa.council.writes`  : the governed actions (capture a task or a
    note, mark a task done, any guarded write).

Layer: outside ``surfaces/`` it never imports an outer shell (see
``tests/test_architecture.py``'s ``council-isolation`` rule).
"""

from lhassa.council import knobs as _knobs  # noqa: F401  (declares Config.council_*)
