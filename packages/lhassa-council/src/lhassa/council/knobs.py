# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Council pack's own ``Config`` knobs (imported by the package itself).

Declared through :func:`lhassa.config.register_config_knob`, so core's class body
knows nothing about Council. The access token is NOT a knob: it lives in Lhassa's
secret store (:mod:`lhassa.security.secrets`, name ``council_token``), never in
``Config``, ``.env`` rows the settings panel can echo, or any JSON file.
"""

from __future__ import annotations

from lhassa.config import register_config_knob


def _bool(raw: str) -> bool:
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


# Council's API origin. The MCP endpoint is <url>/api/mcp, the connection test
# <url>/api/sync/whoami. Plain http is only accepted for localhost.
register_config_knob("council_url", "LHASSA_COUNCIL_URL", "https://api.witara.site")
# Seconds a fetched "today" snapshot is reused by the digest and the Waybar block.
register_config_knob("council_cache_ttl", "LHASSA_COUNCIL_CACHE_TTL", 600.0, float)
# Seconds before a Council call is abandoned.
register_config_knob("council_timeout", "LHASSA_COUNCIL_TIMEOUT", 15.0, float)
# Add Council's tasks, events and focus to the scheduled digest.
register_config_knob("council_digest", "LHASSA_COUNCIL_DIGEST", True, _bool)
# How many days ahead a circle birthday is announced.
register_config_knob("council_birthday_days", "LHASSA_COUNCIL_BIRTHDAY_DAYS", 7, int)
