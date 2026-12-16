"""The Council client: server definition, errors, whoami. All offline."""

from __future__ import annotations

import httpx
import pytest

from lhassa.council.client import CouncilClient, CouncilError, base_url, connected, looks_like_token, server_def
from lhassa.security import secrets

from conftest import TOKEN


def test_the_server_definition_carries_a_placeholder_never_the_token(council):
    sdef = server_def()
    assert sdef == {
        "type": "url",
        "url": "https://council.test/api/mcp",
        "headers": {"Authorization": "Bearer ${secret:council_token}"},
    }
    assert TOKEN not in repr(sdef)


@pytest.mark.parametrize("url", ["http://api.witara.site", "ftp://x", "", "api.witara.site", "https://"])
def test_a_non_https_url_is_refused_so_the_token_never_travels_in_clear(url):
    class Cfg:
        council_url = url

    with pytest.raises(CouncilError) as err:
        base_url(Cfg())
    assert err.value.kind == CouncilError.CONFIG


def test_plain_http_is_fine_for_localhost():
    class Cfg:
        council_url = "http://localhost:3001/"

    assert base_url(Cfg()) == "http://localhost:3001"


def test_looks_like_token():
    assert looks_like_token(TOKEN)
    assert not looks_like_token("cn_pat_short")
    assert not looks_like_token("Bearer " + TOKEN)
    assert not looks_like_token("")


async def test_call_returns_the_structured_result_and_sends_the_right_tool(council):
    council.responses["list_tasks"] = {"tasks": [{"id": "a"}]}
    data = await CouncilClient().call("list_tasks", {"status": "open"})
    assert data == {"tasks": [{"id": "a"}]}
    assert council.calls == [("list_tasks", {"status": "open"})]
    assert TOKEN not in repr(council.server_defs)


async def test_call_when_not_connected_never_reaches_the_network(disconnected):
    with pytest.raises(CouncilError) as err:
        await CouncilClient().call("list_tasks", {})
    assert err.value.kind == CouncilError.NOT_CONNECTED
    assert not connected()


async def test_a_tool_error_is_a_tool_error(council):
    council.responses["get_note"] = "No note with that id."
    with pytest.raises(CouncilError) as err:
        await CouncilClient().call("get_note", {"id": "x"})
    assert err.value.kind == CouncilError.TOOL
    assert "No note" in str(err.value)


async def test_a_text_only_result_falls_back_to_the_json_line(council, monkeypatch):
    from types import SimpleNamespace

    from lhassa.tools import mcp_client

    async def only_text(server_def, tool, args=None):
        return SimpleNamespace(content=[SimpleNamespace(text='Created.\n{"task": {"id": "z"}}')], structuredContent=None, isError=False)

    monkeypatch.setattr(mcp_client, "call_tool", only_text)
    assert await CouncilClient().call("create_task", {}) == {"task": {"id": "z"}}


@pytest.mark.parametrize("raised,kind", [
    (RuntimeError("HTTP 401 Unauthorized"), CouncilError.AUTH),
    (RuntimeError("AUTH_UNAUTHORIZED"), CouncilError.AUTH),
    (RuntimeError("403 TOKEN_SCOPE_MISSING tasks:write"), CouncilError.SCOPE),
    (ExceptionGroup("g", [RuntimeError("401 Unauthorized")]), CouncilError.AUTH),
    (ConnectionError("refused"), CouncilError.NETWORK),
    (RuntimeError("RATE_LIMITED"), CouncilError.NETWORK),
])
async def test_transport_failures_are_classified(council, raised, kind):
    council.responses["list_tasks"] = raised
    with pytest.raises(CouncilError) as err:
        await CouncilClient().call("list_tasks", {})
    assert err.value.kind == kind
    assert TOKEN not in str(err.value)


async def test_a_missing_header_secret_reads_as_not_connected(council, monkeypatch):
    from lhassa.tools import mcp_client

    async def header_boom(*a, **k):
        raise mcp_client.HeaderError("no secret")

    monkeypatch.setattr(mcp_client, "call_tool", header_boom)
    with pytest.raises(CouncilError) as err:
        await CouncilClient().call("list_tasks", {})
    assert err.value.kind == CouncilError.NOT_CONNECTED


def _http(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_whoami_verifies_a_candidate_token_without_storing_it():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        seen["url"] = str(request.url)
        return httpx.Response(200, json={
            "user": {"id": "u1", "name": "Ada"},
            "token": {"id": "t1", "name": "Lhassa", "scopes": ["tasks:write", "tasks:read"], "rateLimitPerMinute": 120, "expiresAt": None},
            "serverTime": "2026-12-15T10:00:00Z",
        })

    who = await CouncilClient(http=_http(handler)).whoami(TOKEN)
    assert seen == {"auth": f"Bearer {TOKEN}", "url": "https://council.test/api/sync/whoami"}
    assert who["user"] == "Ada" and who["scopes"] == ["tasks:read", "tasks:write"] and who["token_name"] == "Lhassa"
    assert not connected()  # verifying stores nothing


async def test_whoami_uses_the_stored_token_by_default():
    secrets.set_secret("council_token", TOKEN)
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"user": {"name": "A"}, "token": {"name": "n", "scopes": []}})

    await CouncilClient(http=_http(handler)).whoami()
    assert seen["auth"] == f"Bearer {TOKEN}"


@pytest.mark.parametrize("status,kind", [(401, CouncilError.AUTH), (403, CouncilError.SCOPE), (500, CouncilError.NETWORK)])
async def test_whoami_errors(status, kind):
    client = CouncilClient(http=_http(lambda r: httpx.Response(status, json={"error": {"code": "X"}})))
    with pytest.raises(CouncilError) as err:
        await client.whoami(TOKEN)
    assert err.value.kind == kind
    assert TOKEN not in str(err.value)


async def test_whoami_with_a_body_that_is_not_a_token_answer_is_refused():
    client = CouncilClient(http=_http(lambda r: httpx.Response(200, json={"user": {"name": "A"}, "token": None})))
    with pytest.raises(CouncilError) as err:
        await client.whoami(TOKEN)
    assert err.value.kind == CouncilError.AUTH


async def test_whoami_network_failure():
    def handler(request):
        raise httpx.ConnectError("down")

    with pytest.raises(CouncilError) as err:
        await CouncilClient(http=_http(handler)).whoami(TOKEN)
    assert err.value.kind == CouncilError.NETWORK


async def test_whoami_without_any_token():
    with pytest.raises(CouncilError) as err:
        await CouncilClient().whoami()
    assert err.value.kind == CouncilError.NOT_CONNECTED


async def test_tool_names(council):
    assert "today_overview" in await CouncilClient().tool_names()
