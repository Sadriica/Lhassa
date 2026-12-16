# Council

Council is the owner's life-data hub: tasks, events, notes, circles, finance. The `lhassa-council` pack (`packages/lhassa-council`) connects Lhassa to it with a scoped personal access token and Council's remote MCP server (`https://api.witara.site/api/mcp`, Streamable HTTP). Lhassa reads today's tasks, events and focus into the digest and the Waybar widget, and captures tasks and notes into Council from the CLI and Telegram, under policies.

Council is a separate product with its own docs: `docs/api/tokens.md` and `docs/api/mcp.md` in its repo list the scopes and tools this page refers to. The pack was written against Council 0.12.0 (personal access tokens, MCP, webhooks, notes sync).

## Connect it

```
lhassa council connect
```

It prints the steps and asks for the token with no echo (or one line on stdin with `--stdin`; the token is never an argument, so it never reaches the shell history).

1. Open Council, go to **Settings > Integrations > Access tokens** and create a token named `Lhassa` with these scopes:

   | Scope | What Lhassa does with it |
   |---|---|
   | `tasks:read` | today's tasks and the focus (digest, Waybar, `lhassa council today`) |
   | `events:read` | today's events and the next event time |
   | `tasks:write` | `lhassa council add`, "add task ...", `lhassa council done` |
   | `notes:write` | `lhassa council note`, "add note ..." |
   | `notes:read` | optional; nothing in the pack reads note bodies yet |

   Do not tick finance or anything else: Lhassa would ask you before using it anyway (see the policies below), and a narrower token limits the damage if it ever leaks.
2. Copy the token (`cn_pat_...`, shown once) and paste it at the prompt.
3. Lhassa checks it with `GET /api/sync/whoami` and, only if Council accepts it, stores it. It then prints who you are, the scopes the token holds, and which of the scopes above are missing (the matching features just stay off).

`lhassa council status` shows the connection again (and verifies it live), `lhassa council disconnect` forgets the token. Revoking it in Council (Settings > Integrations > Access tokens) is what kills it on Council's side; Lhassa cannot do that, because a token cannot manage tokens.

### Where the token lives

In Lhassa's own secret store (`lhassa/security/secrets.py`), never in a config file:

1. `LHASSA_SECRET_COUNCIL_TOKEN` in the environment (a `.env` entry or a systemd credential). Read only; Lhassa never writes it and `disconnect` cannot remove it.
2. Otherwise `~/.lhassa/secrets/council_token`, mode `0600` in a `0700` directory, written atomically. `~/.lhassa` is already withheld by the never-keep policy, the same place as the signing key and the Microsoft token cache.

The token is read at the moment of each call and is never kept on an object, logged, put in the history, or placed in an MCP server definition.

`LHASSA_COUNCIL_URL` (default `https://api.witara.site`) changes the origin. Plain `http` is refused unless the host is localhost, so the token cannot travel in clear.

## What it reads

One `today_overview` call (cached for `LHASSA_COUNCIL_CACHE_TTL`, 600 s, and backed off for 60 s after a failure) feeds three places.

- **The digest.** `lhassa/notify/digest.py` asks every registered pack section for lines (`extensions.register_digest_section`); Council adds, in Lhassa's first person, the tasks due today (overdue counted), the **focus** (the highest priority task, an overdue one first on a tie), the inbox count and today's events with their times. A failing section is left out and never costs you the digest. `LHASSA_COUNCIL_DIGEST=0` turns it off.
- **The Waybar widget.** The state file gets a small `packs.council` block, numbers and one time only (`tasks_due`, `events_left`, `next_event` as HH:MM), never a title (see `doc/waybar.md`). The tooltip shows one line: `3 tasks due, next event 15:00` (Spanish with `LHASSA_WAYBAR_LANG=es`).
- **Reminders.** Circle birthdays (within `LHASSA_COUNCIL_BIRTHDAY_DAYS`, 7) and contact cadence that is overdue appear in the digest, and `lhassa council reminders` lists them. The `council_reminders` action delivers each one once; schedule it with `lhassa task add council_reminders --every daily`.

  **This part is waiting on Council.** In 0.12.0 the token API has no circles tool and no circles scope, so there is nothing to read yet. The pack asks Council which tools the token has and only calls `list_circles` when it exists (the shape it expects is documented in `lhassa/council/circles.py`); until then reminders are simply empty. The date logic is tested on its own.

## What it writes, and under which policy

Every write is a signed task that goes through the same frontier as any other action (`lhassa/council/govern.py`): the allowlist row, the approval queue, the signature check and an episode. Which class a Council tool falls in is decided by its name alone (`lhassa/council/policy.py`).

| Class | Tools | What happens |
|---|---|---|
| read | `today_overview`, `list_tasks`, `list_events`, `search_notes`, `get_note` | allowed; recorded in the history |
| low-risk write | `create_task`, `create_note`, `update_task_status` | allowed by policy (no approval); audited |
| guarded | anything with delete, remove, finance, transaction, budget, payment, transfer, account in its name, and any tool not in the table | parks in the approvals queue; runs only after you approve |

An unknown tool is guarded, never a silent write, so a Council that gains a new tool cannot give Lhassa a new power by shipping it. Council 0.12.0 offers no finance or delete tools; the guarded path exists so that the day it does, nothing is allowed by accident. It is tested with a fake tool.

A guarded write is proposed by Lhassa itself (actor `lhassa-council`), not under your channel label, because Lhassa's approvals flow keeps separation of duties for anything that needs approval: a proposal under your own label could never be approved by you. You approve it as usual (`lhassa approvals`, `/approve <id>`, the dashboard). Anything derived from the world (a web page, an email) has `MUNDO` trust and is parked by the trust rule even for a low-risk write.

### Capture

- CLI: `lhassa council add "Call the notary" --due 2026-12-16 --priority 7`, `lhassa council note "Ideas" --body "..."` (or a body piped on stdin), `lhassa council done 3f2a9c1d` (the first characters of the id, as listed by `lhassa council today`).
- Telegram: say `add task buy milk tomorrow`, `new task: send the report due 2026-12-20`, `add note ideas: what the circle could do`, or in Spanish `añade tarea llamar al notario para mañana`, `nota: comprar pilas`. The text hook (`lhassa/council/capture.py`) only takes a message that starts with one of those phrases, so ordinary conversation ("note that this matters") is never swallowed, and it only acts while Council is connected; otherwise the message goes to the brain as before. `/council`, `/council task ...`, `/council note ...`, `/council done <id>` and `/council status` do the same from the command list.

Replies speak in Lhassa's voice with the usual leads: `Done: I added the task "buy milk" to Council.` / `Listo: añadí la tarea "..." a Council.`; a parked write says `Waiting on your word: ...`; a failure says why (`I could not do that in Council: the token lacks a scope ...`) and never starts with `Done:`.

## The history

Every call lands as one line in `<records_dir>/<instance>/council/<YYYY-MM-DD>.jsonl` (append-only, mode `0600`, through `lhassa.record.EventLog`, every string passed through the never-keep policy):

- a **read** records the tool, who asked (`digest`, `waybar`, `cli`, `chat`, `reminders`) and counts; never titles or note text;
- a **write** records the tool, the Council id, the surface, a correlation id shared with the task's params and episode, and the title cut to 80 characters (the audit has to say which task was added); note bodies are never kept;
- `connect` and `disconnect` record the scopes, never the token.

Council keeps its own audit of every token call (`tool:<name>` in the account activity log), so each action can be matched on both sides.

## The MCP client fix

Lhassa's remote MCP client used to send no headers, so it could not present a Bearer token. A `url` server in `~/.config/lhassa/mcp.json` may now carry `headers`, and a value may reference a secret:

```json
{ "servers": { "council": {
    "type": "url",
    "url": "https://api.witara.site/api/mcp",
    "headers": { "Authorization": "Bearer ${secret:council_token}" } } } }
```

The placeholder is resolved from the secret store when the connection opens. A credential header (`Authorization`, `Cookie`, `X-Api-Key`, ...) with a literal value is refused, and a placeholder whose secret is missing makes the call fail instead of going out unauthenticated. With that entry the generic `mcp__council__<tool>` tools also reach the model's tool loop; the pack does not need it, it builds the same definition itself.

## Webhooks: a later step

Council can push signed events (`task.completed`, `note.changed`, ...) to a URL. Lhassa does run a local HTTP listener (the `lhassa-api` pack, `127.0.0.1:7766`), but a receiver is not built yet, on purpose: Council posts from Railway and refuses private and loopback targets in production, so a receiver needs a public URL (a tunnel or a route on a public host) that the owner has to decide on first. When it exists it needs, at least: the webhook secret kept in the secret store, `HMAC-SHA256(secret, timestamp + "." + rawBody)` checked in constant time with the 5-minute replay window, deduplication on `X-Council-Delivery`, a route exempt from the dashboard token but nothing else, and one history line per delivery.

## Tests

`packages/lhassa-council/tests` (everything offline: the MCP seam is faked, `whoami` uses an httpx mock transport), `tests/test_security_secrets.py`, `tests/test_mcp_client.py` and `tests/test_mcp_client_http.py` (a real local MCP server that answers 401 without the Bearer header).
