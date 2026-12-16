"""Council pack test setup: reuse core's shared fixtures, then load the pack.

Core's ``tests/conftest.py`` only covers ``tests/``; its environment isolation
(log-only notifications, a throwaway brain DB per test) must bind the pack's tests
too, so the module is loaded here by path and its fixtures re-exported. Importing
``lhassa.council.pack`` afterwards registers the pack exactly as ``load_plugins``
does in a real process.

On top of that, every test gets its own secret store, history directory and
Council cache, so nothing ever touches the owner's real ``~/.lhassa`` and no test
can reach the network (the Council call seam is always faked).
"""

import importlib.util
from pathlib import Path

_ROOT_CONFTEST = Path(__file__).resolve().parents[3] / "tests" / "conftest.py"
_spec = importlib.util.spec_from_file_location("lhassa_core_conftest", _ROOT_CONFTEST)
_core_conftest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_core_conftest)
globals().update(
    {k: v for k, v in vars(_core_conftest).items() if not k.startswith("__")}
)

import pytest  # noqa: E402

import lhassa.council.pack  # noqa: E402,F401


@pytest.fixture(autouse=True)
def _council_isolation(tmp_path, monkeypatch):
    from lhassa.config import Config
    from lhassa.council import circles, reads

    monkeypatch.setenv("LHASSA_SECRETS_DIR", str(tmp_path / "secrets"))
    monkeypatch.delenv("LHASSA_SECRET_COUNCIL_TOKEN", raising=False)
    monkeypatch.setattr(Config, "records_dir", str(tmp_path / "records"))
    monkeypatch.setattr(Config, "council_url", "https://council.test")
    reads.clear_cache()
    circles.clear_cache()
    yield
    reads.clear_cache()
    circles.clear_cache()


TOKEN = "cn_pat_" + "t" * 43


class FakeCouncil:
    """Stands in for the MCP seam (``mcp_client.call_tool`` / ``list_tools``).

    ``responses`` maps a tool name to a dict (the structured result), an
    exception to raise, or a callable ``(args) -> dict``. Every call is kept in
    ``calls`` as ``(tool, args)``; ``server_defs`` keeps the definition each call
    was given, so a test can assert the token never appears in one.
    """

    def __init__(self):
        self.calls = []
        self.server_defs = []
        self.responses = {}
        self.tools = ["today_overview", "list_tasks", "list_events", "create_task", "create_note", "update_task_status"]

    @staticmethod
    def result(data=None, *, error=""):
        import json
        from types import SimpleNamespace

        if error:
            return SimpleNamespace(content=[SimpleNamespace(text=error)], structuredContent=None, isError=True)
        return SimpleNamespace(
            content=[SimpleNamespace(text="summary\n" + json.dumps(data or {}))],
            structuredContent=data or {},
            isError=False,
        )

    async def call_tool(self, server_def, tool, arguments=None):
        self.server_defs.append(server_def)
        self.calls.append((tool, dict(arguments or {})))
        resp = self.responses.get(tool, {})
        if callable(resp):
            resp = resp(arguments or {})
        if isinstance(resp, BaseException):
            raise resp
        if isinstance(resp, str):
            return self.result(error=resp)
        return self.result(resp)

    async def list_tools(self, name, server_def):
        from types import SimpleNamespace

        return [SimpleNamespace(name=t) for t in self.tools]

    def called(self, tool):
        return [a for t, a in self.calls if t == tool]


@pytest.fixture
def council(monkeypatch):
    """A connected Council whose MCP seam is fake. No network, ever."""
    from lhassa.security import secrets
    from lhassa.tools import mcp_client

    secrets.set_secret("council_token", TOKEN)
    fake = FakeCouncil()
    monkeypatch.setattr(mcp_client, "call_tool", fake.call_tool)
    monkeypatch.setattr(mcp_client, "list_tools", fake.list_tools)
    yield fake
    from lhassa.council import history

    history.close_all()


@pytest.fixture
def disconnected(monkeypatch):
    """A Council seam that fails loudly if anything calls it while not connected."""
    from lhassa.tools import mcp_client

    async def boom(*a, **k):
        raise AssertionError("Council was called while not connected")

    monkeypatch.setattr(mcp_client, "call_tool", boom)
    monkeypatch.setattr(mcp_client, "list_tools", boom)


def history_lines(config_records_dir=None):
    """Every line written to the Council history this test, parsed."""
    import json
    from pathlib import Path

    from lhassa.config import Config
    from lhassa.council import history

    history.close_all()
    root = Path(config_records_dir or Config.records_dir)
    lines = []
    for f in sorted(root.glob("*/council/*.jsonl")):
        lines += [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    return lines
