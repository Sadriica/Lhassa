# SPDX-License-Identifier: AGPL-3.0-or-later
"""``lhassa council``: connect Council and use it from the terminal.

    lhassa council connect        walk through creating a token, store it, verify it
    lhassa council disconnect     forget the stored token
    lhassa council status         is it connected, as whom, with which scopes
    lhassa council today          today's tasks, events and focus
    lhassa council add <title>    add a task   (--due YYYY-MM-DD, --priority 1..10)
    lhassa council note <title>   add a note   (--body, or the body on stdin)
    lhassa council done <id>      mark a task done (the first characters of its id)
    lhassa council reminders      circle birthdays and cadence that are due

Every write goes through Lhassa's governance (:mod:`lhassa.council.govern`): it is
signed, checked against the allowlist and recorded; a guarded write would wait in
the approvals queue. The token is never taken as an argument (it would land in the
shell history): ``connect`` asks for it with no echo, or reads one line from stdin.
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Optional

import typer
from rich.console import Console

from lhassa.cli.theme import LHASSA_THEME

council_app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Connect Council (tasks, events, notes) and capture into it.",
)


def _out() -> Console:
    return Console(theme=LHASSA_THEME)


def _err() -> Console:
    return Console(stderr=True, theme=LHASSA_THEME)


def _config():
    from lhassa.config import Config

    return Config()


def _dump_json(obj) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()


def _fail(message: str) -> "typer.Exit":
    _err().print(f"[error]✗[/] {message}")
    return typer.Exit(code=1)


# ── connect / disconnect / status ─────────────────────────────────────────────

_STEPS = """\
To connect Council I need a personal access token. Create one:

  1. Open Council and go to Settings > Integrations > Access tokens.
  2. Create a token named "Lhassa" with these scopes:
{scopes}
  3. Copy it (it starts with cn_pat_ and is shown only once) and paste it below.

I store it in my own secret store ({where}) and never in a config file.
A token I am given can be revoked there at any moment.
"""


def connect_cmd(
    stdin: bool = typer.Option(False, "--stdin", help="Read the token from one line of stdin instead of asking."),
    json_out: bool = typer.Option(False, "--json", help="Emit the result as JSON."),
) -> None:
    """Store a Council access token and verify it with whoami."""
    from lhassa.council import history, policy
    from lhassa.council.client import TOKEN_SECRET, CouncilClient, CouncilError, looks_like_token
    from lhassa.security import secrets

    cfg = _config()
    out = _out()
    if not json_out:
        lines = "\n".join(
            f"       {s}" + ("  (optional, to read notes)" if s in policy.OPTIONAL_SCOPES else "")
            for s in (*policy.REQUIRED_SCOPES, *policy.OPTIONAL_SCOPES)
        )
        out.print(_STEPS.format(scopes=lines, where=secrets.secrets_dir()))
        out.print(
            "Finance and deletions are not in the list on purpose: I would ask you first "
            "even if the token allowed them.\n"
        )

    if secrets.source_of(TOKEN_SECRET) == "env":
        token = secrets.get_secret(TOKEN_SECRET) or ""
        from_env = True
    else:
        from_env = False
        if stdin:
            token = sys.stdin.readline().strip()
        else:
            token = typer.prompt("Token", hide_input=True).strip()
    if not looks_like_token(token):
        raise _fail("that does not look like a Council token (it starts with cn_pat_).")

    try:
        who = asyncio.run(CouncilClient(cfg).whoami(token))
    except CouncilError as exc:
        raise _fail(f"I could not verify it, so I stored nothing: {exc}")

    if not from_env:
        try:
            secrets.set_secret(TOKEN_SECRET, token)
        except secrets.SecretError as exc:
            raise _fail(f"I could not store it: {exc}")
    history.record("connect", {"scopes": ",".join(who["scopes"]), "token_name": who["token_name"], "via": "cli"}, config=cfg)

    missing = policy.missing_scopes(who["scopes"])
    if json_out:
        _dump_json({"connected": True, "user": who["user"], "scopes": who["scopes"], "missing_scopes": missing})
        return
    from lhassa.council import voice

    out.print(f"[success]✓[/] {voice.lead('action-result', cfg)}Council is connected as {who['user'] or 'you'} "
              f"(token \"{who['token_name']}\", scopes: {', '.join(who['scopes']) or 'none'}).")
    if from_env:
        out.print("[dim]The token comes from the environment (LHASSA_SECRET_COUNCIL_TOKEN); I stored nothing.[/]")
    if missing:
        out.print(f"[warning]Some things stay off until the token also has: {', '.join(missing)}.[/]")
    out.print("[dim]Next: `lhassa council today`. Schedule circle reminders with "
              "`lhassa task add council_reminders --every daily`.[/]")


def disconnect_cmd(
    json_out: bool = typer.Option(False, "--json", help="Emit the result as JSON."),
) -> None:
    """Forget the stored token (revoke it in Council to make it dead there too)."""
    from lhassa.council import history, reads
    from lhassa.council import circles
    from lhassa.council.client import TOKEN_SECRET
    from lhassa.security import secrets

    removed = secrets.delete_secret(TOKEN_SECRET)
    still_env = secrets.source_of(TOKEN_SECRET) == "env"
    reads.clear_cache()
    circles.clear_cache()
    history.record("disconnect", {"removed": removed, "via": "cli"}, config=_config())
    if json_out:
        _dump_json({"removed": removed, "env_override": still_env})
        return
    out = _out()
    if removed:
        out.print("[success]✓[/] I forgot the Council token.")
    else:
        out.print("[dim]I had no stored Council token.[/]")
    if still_env:
        out.print("[warning]LHASSA_SECRET_COUNCIL_TOKEN is still set in the environment; remove it from your .env.[/]")
    out.print("[dim]To kill it on Council's side too, revoke it in Settings > Integrations > Access tokens.[/]")


def status_cmd(
    json_out: bool = typer.Option(False, "--json", help="Emit the result as JSON."),
) -> None:
    """Show whether Council is connected, as whom and with which scopes."""
    from lhassa.council import policy
    from lhassa.council.client import TOKEN_SECRET, CouncilClient, CouncilError, base_url, connected
    from lhassa.security import secrets

    cfg = _config()
    info: dict = {"connected": connected(), "source": secrets.source_of(TOKEN_SECRET)}
    try:
        info["url"] = base_url(cfg)
    except CouncilError as exc:
        info["url_error"] = str(exc)
    if info["connected"] and "url" in info:
        try:
            who = asyncio.run(CouncilClient(cfg).whoami())
            info.update(user=who["user"], scopes=who["scopes"], token_name=who["token_name"],
                        expires_at=who["expires_at"], missing_scopes=policy.missing_scopes(who["scopes"]), verified=True)
        except CouncilError as exc:
            info.update(verified=False, error=str(exc), error_kind=exc.kind)
    if json_out:
        _dump_json(info)
        return
    out = _out()
    if not info["connected"]:
        out.print("Council is not connected. Run `lhassa council connect`.")
        return
    out.print(f"Council: {info.get('url', '?')} (token from {info['source']})")
    if info.get("verified"):
        out.print(f"[success]✓[/] connected as {info['user'] or 'you'}, token \"{info['token_name']}\"")
        out.print(f"  scopes: {', '.join(info['scopes']) or 'none'}")
        if info["missing_scopes"]:
            out.print(f"  [warning]missing: {', '.join(info['missing_scopes'])}[/]")
        if info.get("expires_at"):
            out.print(f"  expires: {info['expires_at']}")
    else:
        out.print(f"[error]✗[/] {info.get('error') or info.get('url_error')}")
        raise typer.Exit(code=1)


# ── read ──────────────────────────────────────────────────────────────────────

def today_cmd(json_out: bool = typer.Option(False, "--json", help="Emit today as JSON.")) -> None:
    """Today's tasks, events and focus from Council."""
    from lhassa.council import reads
    from lhassa.council.client import connected

    cfg = _config()
    if not connected():
        raise _fail("Council is not connected. Run `lhassa council connect`.")
    snap = asyncio.run(reads.today(cfg, via="cli", force=True))
    if snap is None:
        raise _fail("I could not read Council just now.")
    if json_out:
        _dump_json({"date": snap.date, "tasks": snap.tasks, "events": snap.events, "inbox": snap.inbox,
                    "focus": snap.focus})
        return
    out = _out()
    lines = reads.digest_lines(snap, cfg)
    out.print("\n".join(lines) if lines else "Council has nothing for today.", highlight=False)
    if snap.tasks:
        out.print("[dim]ids (for `lhassa council done`):[/]\n" + "\n".join(reads.task_listing(snap)), highlight=False)


def reminders_cmd(json_out: bool = typer.Option(False, "--json", help="Emit the result as JSON.")) -> None:
    """Circle birthdays and contact cadence that are due (needs a Council that serves circles)."""
    from lhassa.council import circles
    from lhassa.council.client import connected

    if not connected():
        raise _fail("Council is not connected. Run `lhassa council connect`.")
    found = asyncio.run(circles.reminders(_config(), via="cli"))
    if json_out:
        _dump_json([{"kind": r.kind, "name": r.name, "text": r.text, "days": r.days} for r in found])
        return
    out = _out()
    if not found:
        out.print("[dim]No circle reminders are due, or this Council does not serve circles to a token yet.[/]")
        return
    for r in found:
        out.print(f"- {r.text}")


# ── write (governed) ──────────────────────────────────────────────────────────

def _report(outcome, ok_line: str, cfg, json_out: bool) -> None:
    from lhassa.council import voice

    if json_out:
        _dump_json({"state": outcome.state, "message": outcome.message, "task_id": outcome.task_id})
    elif outcome.state == "done":
        _out().print(f"[success]✓[/] {ok_line}")
    elif outcome.state == "parked":
        _out().print(f"[warning]{voice.parked('That needs you', cfg)}[/]")
    if outcome.state == "failed":
        if not json_out:
            _err().print(f"[error]✗[/] {voice.failed(voice.reason_of(outcome.message), cfg)}")
        raise typer.Exit(code=1)


def add_cmd(
    title: str = typer.Argument(..., help="The task."),
    due: Optional[str] = typer.Option(None, "--due", help="Due day, YYYY-MM-DD."),
    priority: Optional[int] = typer.Option(None, "--priority", "-p", min=1, max=10, help="1 (low) to 10."),
    json_out: bool = typer.Option(False, "--json", help="Emit the result as JSON."),
) -> None:
    """Add a task to Council."""
    from lhassa.council import govern, voice
    from lhassa.council.client import connected

    cfg = _config()
    if not connected():
        raise _fail("Council is not connected. Run `lhassa council connect`.")
    params: dict = {"kind": "task", "title": title}
    if due:
        params["due"] = due
    if priority is not None:
        params["priority"] = priority
    outcome = asyncio.run(govern.submit(govern.CAPTURE, params, actor="cli", config=cfg))
    _report(outcome, voice.captured("task", title, cfg), cfg, json_out)


def note_cmd(
    title: str = typer.Argument(..., help="The note's title."),
    body: Optional[str] = typer.Option(None, "--body", "-b", help="The note's text (default: read stdin when piped)."),
    json_out: bool = typer.Option(False, "--json", help="Emit the result as JSON."),
) -> None:
    """Add a note to Council."""
    from lhassa.council import govern, voice
    from lhassa.council.client import connected

    cfg = _config()
    if not connected():
        raise _fail("Council is not connected. Run `lhassa council connect`.")
    if body is None and not sys.stdin.isatty():
        body = sys.stdin.read()
    outcome = asyncio.run(
        govern.submit(govern.CAPTURE, {"kind": "note", "title": title, "content": body or title}, actor="cli", config=cfg)
    )
    _report(outcome, voice.captured("note", title, cfg), cfg, json_out)


def done_cmd(
    task_id: str = typer.Argument(..., help="The task id, or its first characters (see `lhassa council today`)."),
    json_out: bool = typer.Option(False, "--json", help="Emit the result as JSON."),
) -> None:
    """Mark a Council task done."""
    from lhassa.council import govern, reads, voice
    from lhassa.council.client import CouncilError, connected

    cfg = _config()
    if not connected():
        raise _fail("Council is not connected. Run `lhassa council connect`.")
    try:
        found = asyncio.run(reads.find_task(task_id, cfg, via="cli"))
    except CouncilError as exc:
        raise _fail(str(exc))
    if found is None:
        raise _fail("no open task starts with that id (use at least 4 characters).")
    if isinstance(found, list):
        raise _fail("that id matches more than one task; use more characters.")
    outcome = asyncio.run(govern.submit(govern.COMPLETE, {"id": found["id"], "status": "done"}, actor="cli", config=cfg))
    _report(outcome, f"{voice.lead('action-result', cfg)}I marked \"{str(found.get('title'))[:60]}\" done in Council.", cfg, json_out)


council_app.command("connect")(connect_cmd)
council_app.command("disconnect")(disconnect_cmd)
council_app.command("status")(status_cmd)
council_app.command("today")(today_cmd)
council_app.command("reminders")(reminders_cmd)
council_app.command("add")(add_cmd)
council_app.command("note")(note_cmd)
council_app.command("done")(done_cmd)
