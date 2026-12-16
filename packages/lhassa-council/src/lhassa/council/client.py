# SPDX-License-Identifier: AGPL-3.0-or-later
"""The one authenticated door to Council.

Reads and writes go through Council's remote MCP endpoint (``<url>/api/mcp``,
Streamable HTTP, stateless) with ``Authorization: Bearer cn_pat_...``; the
connection test is the REST ``GET <url>/api/sync/whoami``. The token is read from
Lhassa's secret store (:mod:`lhassa.security.secrets`, name ``council_token``)
at the moment of each call and never kept on an object, logged, or put in a
server definition: the definition only carries a ``${secret:council_token}``
placeholder that the MCP client resolves when it opens the connection.

Everything here raises :class:`CouncilError` with a ``kind`` the callers can
branch on and a message that is safe to show the owner (it never contains the
token). The MCP call is injectable (``caller``) so tests use a fake and never
touch the network.
"""

from __future__ import annotations

import json
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urlparse

from lhassa.security import secrets

SERVER_NAME = "council"
TOKEN_SECRET = "council_token"
TOKEN_PREFIX = "cn_pat_"

Caller = Callable[[dict, str, dict], Awaitable[Any]]


class CouncilError(Exception):
    """A Council call failed. ``kind`` is one of the constants below."""

    NOT_CONNECTED = "not_connected"
    AUTH = "auth"
    SCOPE = "scope"
    NETWORK = "network"
    TOOL = "tool"
    CONFIG = "config"

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


def _config(config=None):
    if config is not None:
        return config
    from lhassa.config import Config

    return Config()


def base_url(config=None) -> str:
    """Council's API origin, without a trailing slash.

    Refuses plain ``http`` for anything but localhost, so the token can never be
    sent in clear over a network.
    """
    raw = str(getattr(_config(config), "council_url", "") or "").strip().rstrip("/")
    parsed = urlparse(raw)
    local = (parsed.hostname or "") in {"localhost", "127.0.0.1", "::1"}
    if parsed.scheme == "https" and parsed.hostname:
        return raw
    if parsed.scheme == "http" and local:
        return raw
    raise CouncilError(
        CouncilError.CONFIG,
        "LHASSA_COUNCIL_URL must be an https URL (http is only accepted for localhost)",
    )


def server_def(config=None) -> dict:
    """The MCP server definition for Council: a url plus a secret placeholder."""
    return {
        "type": "url",
        "url": base_url(config) + "/api/mcp",
        "headers": {"Authorization": "Bearer ${secret:%s}" % TOKEN_SECRET},
    }


def connected() -> bool:
    """Whether a token is stored (says nothing about whether it still works)."""
    return secrets.has_secret(TOKEN_SECRET)


def looks_like_token(value: str) -> bool:
    value = (value or "").strip()
    return value.startswith(TOKEN_PREFIX) and len(value) >= len(TOKEN_PREFIX) + 16 and " " not in value


def _unwrap(exc: BaseException) -> BaseException:
    """The innermost real error of an (anyio) exception group."""
    seen = 0
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions and seen < 8:
        exc = exc.exceptions[0]
        seen += 1
    return exc


def _classify(exc: BaseException) -> CouncilError:
    exc = _unwrap(exc)
    if isinstance(exc, CouncilError):
        return exc
    from lhassa.tools.mcp_client import HeaderError

    if isinstance(exc, HeaderError):
        return CouncilError(CouncilError.NOT_CONNECTED, "Council is not connected (no stored token)")
    text = f"{type(exc).__name__} {exc}"
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status == 401 or "401" in text or "Unauthorized" in text or "AUTH_UNAUTHORIZED" in text:
        return CouncilError(CouncilError.AUTH, "Council rejected the token (revoked, expired or wrong)")
    if status == 403 or "403" in text or "TOKEN_SCOPE_MISSING" in text:
        return CouncilError(CouncilError.SCOPE, "the token lacks a scope this needs")
    if status == 429 or "RATE_LIMITED" in text:
        return CouncilError(CouncilError.NETWORK, "Council is rate limiting this token; try again in a minute")
    return CouncilError(CouncilError.NETWORK, f"could not reach Council ({type(exc).__name__})")


def _text_of(result: Any) -> str:
    chunks = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text is not None:
            chunks.append(str(text))
    return "\n".join(chunks).strip()


def _structured(result: Any) -> dict:
    data = getattr(result, "structuredContent", None)
    if isinstance(data, dict):
        return data
    # Council answers "<summary>\n<json>"; fall back to the json line.
    for line in reversed(_text_of(result).splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                parsed = json.loads(line)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                return parsed
    return {}


class CouncilClient:
    """Calls Council tools. Cheap to construct; holds no token."""

    def __init__(self, config=None, *, caller: Optional[Caller] = None, lister=None, http=None) -> None:
        self.config = _config(config)
        self._caller = caller
        self._lister = lister  # async (name, server_def) -> list of tool objects
        self._http = http  # an httpx.AsyncClient (tests pass a MockTransport one)

    def _require_token(self) -> None:
        if not connected():
            raise CouncilError(
                CouncilError.NOT_CONNECTED,
                "Council is not connected; run `lhassa council connect`",
            )

    async def call(self, tool: str, arguments: Optional[dict] = None) -> dict:
        """Run one Council tool; return its structured result (a dict).

        Raises :class:`CouncilError`: not connected, auth, scope, network, or
        ``tool`` for a tool-level error (bad input, item not found).
        """
        self._require_token()
        caller = self._caller
        if caller is None:
            from lhassa.tools import mcp_client

            caller = mcp_client.call_tool
        try:
            result = await caller(server_def(self.config), tool, dict(arguments or {}))
        except CouncilError:
            raise
        except BaseException as exc:
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            raise _classify(exc) from None
        if getattr(result, "isError", False):
            text = _text_of(result) or "Council refused the request"
            lowered = text.lower()
            if "scope" in lowered and "token" in lowered:
                raise CouncilError(CouncilError.SCOPE, text[:200])
            raise CouncilError(CouncilError.TOOL, text[:200])
        return _structured(result)

    async def tool_names(self) -> list[str]:
        """The tools Council offers this token (its scopes decide the list)."""
        self._require_token()
        lister = self._lister
        if lister is None:
            from lhassa.tools import mcp_client

            lister = mcp_client.list_tools
        try:
            tools = await lister(SERVER_NAME, server_def(self.config))
        except BaseException as exc:
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            raise _classify(exc) from None
        return sorted(str(getattr(t, "name", "")) for t in tools if getattr(t, "name", ""))

    async def whoami(self, token: Optional[str] = None) -> dict:
        """``GET /api/sync/whoami``: who the token belongs to and what it may do.

        ``token`` lets ``connect`` verify a candidate before storing it; without
        it the stored token is used. Returns ``{"user", "scopes", "token_name",
        "expires_at", "server_time"}``.
        """
        token = (token or secrets.get_secret(TOKEN_SECRET) or "").strip()
        if not token:
            raise CouncilError(CouncilError.NOT_CONNECTED, "Council is not connected; run `lhassa council connect`")
        url = base_url(self.config) + "/api/sync/whoami"
        try:
            import httpx

            timeout = float(getattr(self.config, "council_timeout", 15.0) or 15.0)
            if self._http is not None:
                resp = await self._http.get(url, headers={"Authorization": f"Bearer {token}"})
            else:
                async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as http:
                    resp = await http.get(url, headers={"Authorization": f"Bearer {token}"})
        except Exception as exc:
            raise CouncilError(CouncilError.NETWORK, f"could not reach Council ({type(exc).__name__})") from None
        if resp.status_code == 401:
            raise CouncilError(CouncilError.AUTH, "Council rejected the token (revoked, expired or wrong)")
        if resp.status_code == 403:
            raise CouncilError(CouncilError.SCOPE, "the token may not call this endpoint")
        if resp.status_code != 200:
            raise CouncilError(CouncilError.NETWORK, f"Council answered {resp.status_code}")
        try:
            data = resp.json()
        except ValueError:
            raise CouncilError(CouncilError.NETWORK, "Council answered something that is not JSON") from None
        tok = data.get("token") if isinstance(data, dict) else None
        user = data.get("user") if isinstance(data, dict) else None
        if not isinstance(tok, dict):
            raise CouncilError(CouncilError.AUTH, "Council did not recognise this token")
        return {
            "user": str((user or {}).get("name") or ""),
            "scopes": sorted(str(s) for s in tok.get("scopes") or []),
            "token_name": str(tok.get("name") or ""),
            "expires_at": tok.get("expiresAt"),
            "server_time": data.get("serverTime"),
        }
