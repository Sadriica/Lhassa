"""Tests for the MCP client; fully offline (no real MCP process or network).

The SDK seams (``_sdk`` / ``_list_server_tools`` / ``_call_server_tool``) are
monkeypatched, so connect + list_tools + call_tool are simulated in-process.
Covers: config loading, namespaced discovery, registration onto a fake LLM, an
invocable tool returning the stubbed result, and the defensive graceful-empty
paths (missing SDK / missing config / unreachable server).
"""

import json
import types

import pytest
import pytest_asyncio  # noqa: F401

from lhassa.tools import mcp_client as mc


def _pipecat_available() -> bool:
    """Whether ``FunctionSchema`` can be imported.

    ``mcp_client._build_schema`` imports pipecat LAZILY and returns ``None``
    when it is absent; the module is deliberately usable without the voice
    extra (``lhassa mcp list`` must work on a headless install). A test that
    asserts a schema unconditionally therefore encodes a dependency the code
    explicitly does not have, and fails on any base-deps environment while
    passing on a dev machine that happens to have pipecat installed.
    """
    try:
        from pipecat.adapters.schemas.function_schema import FunctionSchema  # noqa: F401
    except Exception:
        return False
    return True


# ── fakes ───────────────────────────────────────────────────────────────────────

class FakeTool:
    """Stand-in for an MCP ``Tool`` object."""

    def __init__(self, name, description="", input_schema=None):
        self.name = name
        self.description = description
        self.inputSchema = input_schema or {
            "type": "object",
            "properties": {"q": {"type": "string"}},
            "required": ["q"],
        }


class FakeLLM:
    """Stand-in for the pipecat LLM service; records registered functions."""

    def __init__(self):
        self.functions = {}

    def register_function(self, name, handler):
        self.functions[name] = handler


class FakeParams:
    """Stand-in for ``FunctionCallParams``: captures the callback result."""

    def __init__(self, arguments):
        self.arguments = arguments
        self.result = None

    async def result_callback(self, value):
        self.result = value


def _write_config(tmp_path, servers):
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"servers": servers}))
    return str(path)


SAMPLE_SERVERS = {
    "files": {"type": "stdio", "command": ["mcp-server-filesystem", "/data"]},
}


# ── config loading ──────────────────────────────────────────────────────────────

def test_load_config_reads_sample(tmp_path):
    path = _write_config(tmp_path, SAMPLE_SERVERS)
    cfg = mc.load_config(path)
    assert "files" in cfg["servers"]
    assert cfg["servers"]["files"]["command"][0] == "mcp-server-filesystem"


def test_load_config_missing_file_is_empty():
    assert mc.load_config("/no/such/path/mcp.json") == {"servers": {}}


def test_load_config_garbage_is_empty(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{not valid json")
    assert mc.load_config(str(p)) == {"servers": {}}


def test_namespacing():
    assert mc.namespaced("files", "read") == "mcp__files__read"


# ── discovery → namespaced tools ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_load_mcp_tools_namespaces(tmp_path, monkeypatch):
    path = _write_config(tmp_path, SAMPLE_SERVERS)

    async def fake_list(name, server_def):
        return [FakeTool("read"), FakeTool("write")]

    monkeypatch.setattr(mc, "sdk_available", lambda: True)
    monkeypatch.setattr(mc, "_list_server_tools", fake_list)

    tools = await mc.load_mcp_tools(path=path)
    names = {t["name"] for t in tools}
    assert names == {"mcp__files__read", "mcp__files__write"}
    read = next(t for t in tools if t["name"] == "mcp__files__read")
    # Namespacing is this test's actual subject; always asserted.
    assert read["server"] == "files" and read["tool"] == "read"
    # The pipecat schema is OPTIONAL by design (see _pipecat_available).
    if _pipecat_available():
        assert read["schema"] is not None
        assert read["schema"].name == "mcp__files__read"
    else:
        assert read["schema"] is None


@pytest.mark.asyncio
async def test_register_and_invoke(tmp_path, monkeypatch):
    path = _write_config(tmp_path, SAMPLE_SERVERS)

    async def fake_list(name, server_def):
        return [FakeTool("read")]

    async def fake_call(server_def, tool_name, arguments):
        return f"stubbed:{tool_name}:{arguments.get('q')}"

    monkeypatch.setattr(mc, "sdk_available", lambda: True)
    monkeypatch.setattr(mc, "_list_server_tools", fake_list)
    monkeypatch.setattr(mc, "_call_server_tool", fake_call)

    tools = await mc.load_mcp_tools(path=path)
    llm = FakeLLM()
    registered = await mc.register_mcp_tools(llm, tools)
    assert registered == ["mcp__files__read"]
    assert "mcp__files__read" in llm.functions

    # the registered handler is invocable and returns the stubbed result
    params = FakeParams({"q": "hello"})
    await llm.functions["mcp__files__read"](params)
    assert params.result == "stubbed:read:hello"


@pytest.mark.asyncio
async def test_handler_never_raises_on_call_error(tmp_path, monkeypatch):
    path = _write_config(tmp_path, SAMPLE_SERVERS)

    async def fake_list(name, server_def):
        return [FakeTool("read")]

    async def boom(server_def, tool_name, arguments):
        raise RuntimeError("server died mid-call")

    monkeypatch.setattr(mc, "sdk_available", lambda: True)
    monkeypatch.setattr(mc, "_list_server_tools", fake_list)
    monkeypatch.setattr(mc, "_call_server_tool", boom)

    tools = await mc.load_mcp_tools(path=path)
    params = FakeParams({"q": "x"})
    await tools[0]["handler"](params)  # must not raise
    assert "MCP error" in params.result


# ── defensive graceful-empty paths ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_missing_sdk_returns_empty(tmp_path, monkeypatch):
    path = _write_config(tmp_path, SAMPLE_SERVERS)
    monkeypatch.setattr(mc, "_sdk", lambda: None)  # SDK absent
    assert mc.sdk_available() is False
    tools = await mc.load_mcp_tools(path=path)
    assert tools == []


@pytest.mark.asyncio
async def test_missing_config_returns_empty(monkeypatch):
    monkeypatch.setattr(mc, "sdk_available", lambda: True)
    tools = await mc.load_mcp_tools(path="/no/such/mcp.json")
    assert tools == []


@pytest.mark.asyncio
async def test_unreachable_server_returns_empty(tmp_path, monkeypatch):
    path = _write_config(tmp_path, SAMPLE_SERVERS)

    async def unreachable(name, server_def):
        # mirrors the real _list_server_tools swallow-and-return-[] on failure
        return []

    monkeypatch.setattr(mc, "sdk_available", lambda: True)
    monkeypatch.setattr(mc, "_list_server_tools", unreachable)
    tools = await mc.load_mcp_tools(path=path)
    assert tools == []  # no raise, just nothing discovered


@pytest.mark.asyncio
async def test_real_list_server_tools_swallows_failure(tmp_path):
    # No monkeypatch of the seam: a bogus stdio command must fail gracefully.
    server_def = {"type": "stdio", "command": ["definitely-not-a-real-binary-xyz"]}
    out = await mc._list_server_tools("files", server_def)
    assert out == []


# ── pull_postulaciones (MCP-backed source for the typed task) ─────────────────────

@pytest.mark.asyncio
async def test_pull_postulaciones_parses_json(tmp_path, monkeypatch):
    path = _write_config(tmp_path, SAMPLE_SERVERS)
    monkeypatch.setattr(mc.Config, "mcp_config_path", path)

    async def fake_call(server_def, tool_name, arguments):
        return json.dumps([
            {"empresa": "Acme", "rol": "Intern", "estado": "enviada"},
            {"empresa": "Beta"},
        ])

    monkeypatch.setattr(mc, "_call_server_tool", fake_call)
    items = await mc.pull_postulaciones("mcp__files__list_apps")
    assert len(items) == 2
    assert items[0]["empresa"] == "Acme"


@pytest.mark.asyncio
async def test_pull_postulaciones_bad_name_empty():
    assert await mc.pull_postulaciones("not_namespaced") == []


def test_parse_postulaciones_object_with_items():
    text = json.dumps({"items": [{"empresa": "X"}], "meta": 1})
    assert mc._parse_postulaciones(text) == [{"empresa": "X"}]


def test_parse_postulaciones_garbage_empty():
    assert mc._parse_postulaciones("not json") == []


# ── CLI listing helper ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_mcp_list_lines(tmp_path, monkeypatch):
    path = _write_config(tmp_path, SAMPLE_SERVERS)

    async def fake_list(name, server_def):
        return [FakeTool("read")]

    monkeypatch.setattr(mc, "sdk_available", lambda: True)
    monkeypatch.setattr(mc, "_list_server_tools", fake_list)

    lines = await mc.mcp_list_lines(path)
    text = "\n".join(lines)
    assert "files" in text
    assert "mcp__files__read" in text


@pytest.mark.asyncio
async def test_mcp_list_lines_no_servers(tmp_path):
    path = _write_config(tmp_path, {})
    lines = await mc.mcp_list_lines(path)
    assert any("No MCP servers configured" in line for line in lines)


# ── headers on the url transport (secret placeholders) ──────────────────────────


def _store(tmp_path, monkeypatch, **values):
    monkeypatch.setenv("LHASSA_SECRETS_DIR", str(tmp_path / "secrets"))
    from lhassa.security import secrets

    for name, value in values.items():
        secrets.set_secret(name, value)


def test_build_headers_resolves_a_secret_placeholder(tmp_path, monkeypatch):
    _store(tmp_path, monkeypatch, tok="cn_pat_abc")
    sdef = {"type": "url", "url": "https://x/mcp", "headers": {"Authorization": "Bearer ${secret:tok}", "X-Client": "lhassa"}}
    assert mc.build_headers(sdef) == {"Authorization": "Bearer cn_pat_abc", "X-Client": "lhassa"}


def test_build_headers_none_without_headers():
    assert mc.build_headers({"type": "url", "url": "https://x/mcp"}) is None
    assert mc.build_headers({"headers": {}}) is None


def test_a_literal_credential_header_is_refused_without_echoing_it(tmp_path, monkeypatch):
    _store(tmp_path, monkeypatch)
    for name in ("Authorization", "authorization", "Cookie", "X-Api-Key"):
        with pytest.raises(mc.HeaderError) as err:
            mc.build_headers({"headers": {name: "Bearer cn_pat_PLAINTEXT"}})
        assert "PLAINTEXT" not in str(err.value)


def test_a_placeholder_for_a_missing_secret_never_goes_out_half_filled(tmp_path, monkeypatch):
    _store(tmp_path, monkeypatch)
    with pytest.raises(mc.HeaderError):
        mc.build_headers({"headers": {"Authorization": "Bearer ${secret:absent}"}})


@pytest.mark.parametrize("headers", [["a"], {"Bad Name:": "x"}, {"X-A": 3}, {"": "x"}])
def test_malformed_headers_are_refused(headers):
    with pytest.raises(mc.HeaderError):
        mc.build_headers({"headers": headers})


def test_a_resolved_multiline_secret_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("LHASSA_SECRET_TOK", "a\nInjected: yes")
    with pytest.raises(mc.HeaderError):
        mc.build_headers({"headers": {"Authorization": "Bearer ${secret:tok}"}})


async def test_the_url_transport_passes_the_headers_to_the_sdk(tmp_path, monkeypatch):
    _store(tmp_path, monkeypatch, tok="cn_pat_abc")
    seen = {}

    class FakeSession:
        def __init__(self, read, write): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def initialize(self): pass
        async def list_tools(self):
            return types.SimpleNamespace(tools=[types.SimpleNamespace(name="t", description="", inputSchema={})])
        async def call_tool(self, name, args):
            return types.SimpleNamespace(content=[types.SimpleNamespace(text="ok")], isError=False)

    class FakeTransport:
        def __init__(self, url, **kw): seen["url"], seen["kw"] = url, kw
        async def __aenter__(self): return (None, None, lambda: None)
        async def __aexit__(self, *a): return False

    import mcp
    import mcp.client.streamable_http as sh

    monkeypatch.setattr(mcp, "ClientSession", FakeSession)
    monkeypatch.setattr(sh, "streamablehttp_client", FakeTransport)
    sdef = {"type": "url", "url": "https://x/mcp", "headers": {"Authorization": "Bearer ${secret:tok}"}}
    assert [t.name for t in await mc._list_server_tools("s", sdef)] == ["t"]
    assert seen["kw"] == {"headers": {"Authorization": "Bearer cn_pat_abc"}}
    seen.clear()
    result = await mc.call_tool(sdef, "t", {})
    assert result.content[0].text == "ok"
    assert seen["kw"] == {"headers": {"Authorization": "Bearer cn_pat_abc"}}
    seen.clear()
    assert await mc._call_server_tool(sdef, "t", {}) == "ok"


async def test_a_url_server_with_a_bad_header_is_skipped_not_called_unauthenticated(tmp_path, monkeypatch):
    _store(tmp_path, monkeypatch)
    sdef = {"type": "url", "url": "https://x/mcp", "headers": {"Authorization": "Bearer ${secret:absent}"}}
    assert await mc._list_server_tools("s", sdef) == []
    with pytest.raises(mc.HeaderError):
        await mc.call_tool(sdef, "t", {})
