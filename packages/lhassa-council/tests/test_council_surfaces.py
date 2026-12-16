"""The surfaces: Telegram capture, /council, the CLI, the digest and Waybar wiring, the pack."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from typer.testing import CliRunner

import lhassa.config as _lc
from lhassa.council import capture, govern, reads
from lhassa.council.client import CouncilClient, CouncilError, connected
from lhassa.council.surfaces import commands, hooks
from lhassa.council.surfaces.cli import council_app
from lhassa.security import secrets

from conftest import TOKEN, history_lines

UUID = "3f2a9c1d-0000-4000-8000-000000000001"
OVERVIEW = {
    "date": "2026-12-15", "timeZone": "UTC", "inboxCount": 0,
    "tasksDue": [{"id": UUID, "title": "Call the notary", "dueDate": "2026-12-15", "overdue": False, "priority": 5}],
    "events": [{"id": "e", "title": "Dentist", "startAt": "2026-12-15T15:00:00.000Z", "endAt": None}],
}


# ── Telegram capture ──────────────────────────────────────────────────────────

async def test_add_task_from_telegram_lands_in_council_and_replies_in_voice(council):
    council.responses["create_task"] = {"task": {"id": UUID, "title": "buy milk", "status": "open"}}
    said = []

    async def reply(text):
        said.append(text)
        return True

    handled = await hooks.on_text("add task buy milk tomorrow", config=_lc.Config(), chat_id="1", reply=reply)
    assert handled is True
    assert said == ['Done: I added the task "buy milk" to Council.']
    (args,) = council.called("create_task")
    assert args == {"title": "buy milk", "dueDate": (date.today() + timedelta(days=1)).isoformat()}
    (line,) = [x for x in history_lines() if x["t"] == "write"]
    assert line["via"] == "telegram" and line["ok"] is True


async def test_a_spanish_sentence_gets_a_spanish_reply(council):
    council.responses["create_task"] = {"task": {"id": UUID, "title": "x", "status": "open"}}
    said = []

    async def reply(text):
        said.append(text)

    await hooks.on_text("añade tarea llamar al notario", config=_lc.Config(), reply=reply)
    assert said == ['Listo: añadí la tarea "llamar al notario" a Council.']


async def test_ordinary_chat_falls_through_untouched(council):
    for text in ["how are you", "note that this matters", "task force meeting at 5", "/council today", "add milk to the list"]:
        assert await hooks.on_text(text, config=_lc.Config(), reply=None) is False
    assert council.calls == []


async def test_a_capture_sentence_when_not_connected_falls_through_to_the_brain(disconnected):
    assert await hooks.on_text("add task buy milk", config=_lc.Config(), reply=None) is False


async def test_a_failed_capture_says_why(council):
    council.responses["create_task"] = RuntimeError("403 TOKEN_SCOPE_MISSING")
    said = []

    async def reply(text):
        said.append(text)

    assert await hooks.on_text("add task x", config=_lc.Config(), reply=reply) is True
    assert said[0].startswith("I could not do that in Council:") and "scope" in said[0]
    assert "Done:" not in said[0]


async def test_a_broken_hook_never_raises(council, monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(hooks, "capture_reply", boom)
    assert await hooks.on_text("add task x", config=_lc.Config(), reply=None) is False


# ── /council ──────────────────────────────────────────────────────────────────

async def test_council_command_today_task_note_done_status(council):
    council.responses["today_overview"] = OVERVIEW
    out = await commands._cmd_council("", config=_lc.Config())
    assert "Call the notary" in out and "3f2a9c1d" in out and "Dentist" in out

    council.responses["create_task"] = {"task": {"id": UUID, "title": "x", "status": "open"}}
    assert (await commands._cmd_council("task pay rent", config=_lc.Config())).startswith("Done: I added the task")
    council.responses["create_note"] = {"note": {"id": UUID, "title": "Ideas", "tags": []}}
    assert "note" in await commands._cmd_council("note Ideas: a body", config=_lc.Config())
    assert council.called("create_note") == [{"title": "Ideas", "content": "a body"}]

    council.responses["list_tasks"] = {"tasks": OVERVIEW["tasksDue"]}
    council.responses["update_task_status"] = {"task": {"id": UUID, "title": "Call the notary", "status": "done"}}
    assert (await commands._cmd_council("done 3f2a", config=_lc.Config())) == 'Done: I marked "Call the notary" done in Council.'
    assert "no open task" in await commands._cmd_council("done ffff", config=_lc.Config())
    assert "connected" in await commands._cmd_council("status", config=_lc.Config())
    assert "Usage" in await commands._cmd_council("help", config=_lc.Config())


async def test_council_command_when_not_connected(disconnected):
    assert "lhassa council connect" in await commands._cmd_council("today", config=_lc.Config())
    assert "not connected" in (await commands._cmd_council("status", config=_lc.Config())).lower()


async def test_connecting_is_never_done_over_chat(council):
    out = await commands._cmd_council(f"connect {TOKEN}", config=_lc.Config())
    assert TOKEN not in out and "Usage" in out


# ── the CLI ───────────────────────────────────────────────────────────────────

WHO = {"user": "Ada", "scopes": ["events:read", "tasks:read", "tasks:write"], "token_name": "Lhassa", "expires_at": None, "server_time": "x"}


@pytest.fixture
def whoami(monkeypatch):
    seen = {}

    async def fake(self, token=None):
        seen["token"] = token
        if token == "cn_pat_" + "r" * 43:
            raise CouncilError(CouncilError.AUTH, "Council rejected the token")
        return dict(WHO)

    monkeypatch.setattr(CouncilClient, "whoami", fake)
    return seen


def run(*args, input=None):
    return CliRunner().invoke(council_app, list(args), input=input)


def test_connect_stores_the_token_in_the_secret_store_after_verifying(whoami, tmp_path):
    res = run("connect", "--stdin", input=TOKEN + "\n")
    assert res.exit_code == 0, res.output
    assert whoami["token"] == TOKEN
    assert secrets.get_secret("council_token") == TOKEN and connected()
    assert "Settings > Integrations > Access tokens" in res.output
    for scope in ("tasks:read", "events:read", "tasks:write", "notes:write"):
        assert scope in res.output
    assert "Council is connected as Ada" in res.output and "Done:" in res.output
    assert "notes:write" in res.output.split("stay off")[-1]  # the one scope this token lacks
    assert TOKEN not in res.output
    assert [x["t"] for x in history_lines()] == ["connect"] and TOKEN not in json.dumps(history_lines())
    assert (tmp_path / "secrets" / "council_token").exists()


def test_connect_prompts_with_no_echo_when_not_piped(whoami):
    res = run("connect", input=TOKEN + "\n")
    assert res.exit_code == 0 and connected()
    assert TOKEN not in res.output.replace("Token:", "")


def test_connect_stores_nothing_when_verification_fails(whoami):
    rejected = "cn_pat_" + "r" * 43
    res = run("connect", "--stdin", input=rejected + "\n")
    assert res.exit_code == 1 and not connected()
    assert "stored nothing" in " ".join(res.output.split())
    assert not secrets.secrets_dir().exists() or not any(secrets.secrets_dir().iterdir())


def test_connect_refuses_something_that_is_not_a_token(whoami):
    res = run("connect", "--stdin", input="hunter2\n")
    assert res.exit_code == 1 and not connected() and whoami == {}


def test_connect_json(whoami):
    res = run("connect", "--stdin", "--json", input=TOKEN + "\n")
    data = json.loads(res.output)
    assert data["connected"] and data["missing_scopes"] == ["notes:write"]


def test_connect_with_an_env_token_stores_nothing(whoami, monkeypatch, tmp_path):
    monkeypatch.setenv("LHASSA_SECRET_COUNCIL_TOKEN", TOKEN)
    res = run("connect", "--stdin")
    assert res.exit_code == 0 and "stored nothing" in " ".join(res.output.split())
    assert not (tmp_path / "secrets" / "council_token").exists()


def test_disconnect_forgets_the_token_and_the_cache(council):
    reads._cache["k"] = (0, reads.Today())
    res = run("disconnect")
    assert res.exit_code == 0 and not connected() and not reads._cache
    assert "revoke it in Settings" in res.output
    assert history_lines()[-1]["t"] == "disconnect"
    assert "no stored" in run("disconnect").output.lower()


def test_disconnect_mentions_an_env_override(monkeypatch):
    monkeypatch.setenv("LHASSA_SECRET_COUNCIL_TOKEN", TOKEN)
    assert "still set in the environment" in run("disconnect").output


def test_status(whoami, council):
    res = run("status")
    assert res.exit_code == 0 and "connected as Ada" in res.output and "missing: notes:write" in res.output
    data = json.loads(run("status", "--json").output)
    assert data["verified"] and data["source"] == "file" and data["url"] == "https://council.test"


def test_status_when_not_connected(disconnected):
    assert "not connected" in run("status").output.lower()
    assert json.loads(run("status", "--json").output)["connected"] is False


def test_status_when_the_token_is_dead(council, monkeypatch):
    async def dead(self, token=None):
        raise CouncilError(CouncilError.AUTH, "Council rejected the token (revoked, expired or wrong)")

    monkeypatch.setattr(CouncilClient, "whoami", dead)
    res = run("status")
    assert res.exit_code == 1 and "rejected" in res.output


def test_today_add_note_done_through_the_cli(council):
    council.responses["today_overview"] = OVERVIEW
    out = run("today").output
    assert "Call the notary" in out and "3f2a9c1d" in out
    assert json.loads(run("today", "--json").output)["focus"]["title"] == "Call the notary"

    council.responses["create_task"] = {"task": {"id": UUID, "title": "Pay rent", "status": "open"}}
    res = run("add", "Pay rent", "--due", "2026-12-20", "--priority", "7")
    assert res.exit_code == 0 and 'Done: I added the task "Pay rent" to Council.' in res.output
    assert council.called("create_task") == [{"title": "Pay rent", "dueDate": "2026-12-20", "priority": 7}]

    council.responses["create_note"] = {"note": {"id": UUID, "title": "T", "tags": []}}
    assert run("note", "T", "--body", "text").exit_code == 0
    assert council.called("create_note") == [{"title": "T", "content": "text"}]

    council.responses["list_tasks"] = {"tasks": OVERVIEW["tasksDue"]}
    council.responses["update_task_status"] = {"task": {"id": UUID, "title": "Call the notary", "status": "done"}}
    res = run("done", "3f2a9c")
    assert res.exit_code == 0 and "marked" in res.output
    assert run("done", "zzzz").exit_code == 1


def test_a_bad_due_date_fails_cleanly(council):
    res = run("add", "x", "--due", "tomorrow")
    assert res.exit_code == 1 and "YYYY-MM-DD" in res.output and council.calls == []


def test_the_cli_refuses_everything_when_not_connected(disconnected):
    for args in (["today"], ["add", "x"], ["note", "x", "--body", "y"], ["done", "abcd"], ["reminders"]):
        res = run(*args)
        assert res.exit_code == 1 and "lhassa council connect" in res.output


def test_reminders_with_no_circles(council):
    res = run("reminders")
    assert res.exit_code == 0 and "No circle reminders" in res.output


# ── the pack ──────────────────────────────────────────────────────────────────

def test_the_pack_registers_everything():
    from lhassa.core.actions import ACTIONS
    from lhassa.extensions import CLI_APPS, DIGEST_SECTIONS, PACKS, WAYBAR_SECTIONS
    from lhassa.notify.commands import COMMANDS
    from lhassa.notify.inbound_hooks import INBOUND_HOOKS

    assert PACKS.get_or_none("council") is not None
    assert "council" in CLI_APPS and "council" in DIGEST_SECTIONS and "council" in WAYBAR_SECTIONS
    assert "council" in COMMANDS and INBOUND_HOOKS.get_or_none("council") is not None
    for name in ("council_capture", "council_complete_task", "council_guarded", "council_reminders"):
        assert name in ACTIONS


def test_the_reminders_action_is_blocked_until_connected(disconnected):
    from lhassa.core.actions import precondition_unmet

    assert "not connected" in precondition_unmet("council_reminders")


async def test_the_reminders_action_is_a_clean_noop_without_circles(council):
    from lhassa.council.surfaces.actions import council_reminders

    assert await council_reminders({}) == "council_reminders: 0 reminders due"


async def test_the_reminders_action_delivers_once(council, monkeypatch):
    from lhassa.council import circles
    from lhassa.council.surfaces import actions
    from lhassa.org import deliver as deliver_mod

    council.tools.append("list_circles")
    today = date.today()
    council.responses["list_circles"] = {"members": [{"name": "Ana", "birthday": f"1990-{today.month:02d}-{today.day:02d}"}]}
    sent = []

    async def fake_deliver(**kw):
        sent.append(kw["text"])
        return True, "a1"

    monkeypatch.setattr(deliver_mod, "deliver", fake_deliver)
    first = await actions.council_reminders({})
    second = await actions.council_reminders({})
    assert first == "council_reminders: 1 due, 1 delivered" and second == "council_reminders: 1 due, 0 delivered"
    assert sent == ["It is Ana's birthday today."]
    assert circles.TOOL in [c[0] for c in council.calls]


async def test_the_digest_picks_up_the_council_section(council):
    from lhassa.notify import digest

    council.responses["today_overview"] = OVERVIEW
    text = await digest.build_digest(_lc.Config())
    assert "📋 Council: 1 task(s) due today" in text and "Focus: Call the notary" in text


async def test_a_dead_council_does_not_cost_the_owner_the_digest(council):
    from lhassa.notify import digest

    council.responses["today_overview"] = ConnectionError("down")
    text = await digest.build_digest(_lc.Config())
    assert "Council" not in text and text


async def test_the_waybar_state_gets_the_council_block(council):
    from lhassa.views import waybar_state

    council.responses["today_overview"] = OVERVIEW
    packs = await waybar_state.collect_pack_sections()
    assert packs["council"]["tasks_due"] == 1 and "notary" not in json.dumps(packs)


def test_capture_module_is_the_only_parser():
    assert capture.parse("add task x") is not None
    assert govern.CAPTURE == "council_capture"
