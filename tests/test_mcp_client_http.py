# SPDX-License-Identifier: AGPL-3.0-or-later
"""The url transport against a REAL local MCP server over HTTP (127.0.0.1 only).

A tiny FastMCP app behind a bearer check: it answers 401 without the right
``Authorization`` header, which is exactly what Council does. Proves the client
actually puts the header on the wire, resolved from the secret store, and that a
client with no token is turned away. Needs ``uvicorn`` (the api pack); skipped on
core alone.
"""

from __future__ import annotations

import socket
import threading
import time

import pytest

uvicorn = pytest.importorskip("uvicorn")
fastmcp = pytest.importorskip("mcp.server.fastmcp")

from lhassa.security import secrets  # noqa: E402
from lhassa.tools import mcp_client as mc  # noqa: E402

TOKEN = "cn_pat_" + "x" * 43


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server():
    server_app = fastmcp.FastMCP("fake-council", stateless_http=True, json_response=True)

    @server_app.tool()
    def echo(text: str) -> str:
        """Echo."""
        return f"echo:{text}"

    inner = server_app.streamable_http_app()

    async def app(scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            if headers.get(b"authorization") != f"Bearer {TOKEN}".encode():
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json")]})
                await send({"type": "http.response.body", "body": b'{"error":{"code":"AUTH_UNAUTHORIZED"}}'})
                return
        await inner(scope, receive, send)

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="on")
    srv = uvicorn.Server(config)
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    assert srv.started, "local MCP server did not start"
    yield f"http://127.0.0.1:{port}/mcp"
    srv.should_exit = True
    thread.join(timeout=5)


async def test_the_bearer_token_from_the_secret_store_reaches_the_server(server, tmp_path, monkeypatch):
    monkeypatch.setenv("LHASSA_SECRETS_DIR", str(tmp_path / "secrets"))
    secrets.set_secret("council_token", TOKEN)
    sdef = {"type": "url", "url": server, "headers": {"Authorization": "Bearer ${secret:council_token}"}}
    tools = await mc._list_server_tools("fake", sdef)
    assert [t.name for t in tools] == ["echo"]
    assert await mc._call_server_tool(sdef, "echo", {"text": "hi"}) == "echo:hi"


async def test_without_headers_the_server_turns_the_client_away(server):
    sdef = {"type": "url", "url": server}
    assert await mc._list_server_tools("fake", sdef) == []
    with pytest.raises(BaseException):
        await mc._call_server_tool(sdef, "echo", {"text": "hi"})
