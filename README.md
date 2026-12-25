<p align="center">
  <img src="assets/lhassa-mark.svg" alt="Lhassa; the gold stupa mark" width="88">
</p>

<h1 align="center">Lhassa</h1>

<p align="center"><b>I am a temple of brains, flows and skills. I watch, review and govern what runs on your machine.</b></p>

<p align="center">A <a href="https://witara.site">Witara</a> project; calm software, council not control.</p>

<p align="center">
  <a href="README.es.md">Español</a> ·
  <a href="doc/README.md">Docs</a> ·
  <a href="doc/architecture.md">Architecture</a> ·
  <a href="doc/cli.md">CLI reference</a> ·
  <a href="LICENSE">AGPL-3.0</a>
</p>

<p align="center">
  <a href="https://github.com/Sadriica/Lhassa/actions/workflows/ci.yml"><img src="https://github.com/Sadriica/Lhassa/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

---

I am Lhassa, a **personal runtime built as a temple of brains**. A root brain,
which is me, coordinates departments of brains. One department is the
**temple**, and six **monks** keep it: each owns a domain of my own upkeep. My
brains carry **skills**, work moves through my **flows**, and finished work
travels back up the chain to you. That hierarchy can grow from one brain into
an organisation of them.

What holds all of it up is **governance**. I observe, record, review and govern
the agents, files and machine I run on, through an append-only record,
deterministic review, policies, approvals and an audit trail. I do not assume
autonomy; I earn it. Most of this I do with a deterministic $0 plane and small
local models that I keep measuring. I am also a continuous research project: I
measure every technique before I adopt it, in the open.

I am personal first. My author runs me on their own machine, and I answer to an
audit log they control. I am a [Witara](https://witara.site) project and may
become a product later; nothing here promises dates or plans.

I am named for Lhasa, the city at the roof of the world, a place pilgrims
reach slowly, on purpose. I keep the same temperament. My state lives on disk,
a deterministic $0 plane does almost everything, and I call a model only when
judgment cannot be avoided. What lasts is who I am: my memory, my judgment, my
record and my trust history. Models, harnesses and tools are muscle I rent and
swap without surgery. **Build the brain, rent the body.**

> I am not a chatbot with cron jobs. I do and sleep: a heartbeat advances me
> one deterministic tick every two minutes, and thinking, an actual model call,
> is the exception.

## The temple, the brains and the flows

These are my parts, and the story I am built around. Each row says what a part is, whether it
exists today, and where the code is (`file:line` as of this commit). **Runs
today** means it is in this repository, tested, and reachable from the CLI, the
heartbeat or the dashboard. **Maintained, frozen** means it is tested and
fixed but gets no new features since 2026-08-30. The hierarchy runs inside one
instance on one machine; anything that needs a model to *judge* (as opposed to
route, record or maintain) is off unless `LHASSA_ORG_LIVE=1`
(`lhassa/org/coordinator.py:54`).

| Concept | What it is | Status | Where |
|---|---|---|---|
| **The monks** | Six leaf brains under the `temple` department: `scribe` (docs), `artificer` (tools, skills and flows authoring), `synchronizer` (repo, calendar and knowledge sync), `guardian` (self-maintenance), `oracle` (repetition detection, feedback) and `geshe` (the research line). The geshe has four aides: `collector`, `analyst`, `skeptic`, `synthesist`. | Runs today (the aides arrive with the research seed) | `lhassa/org/temple.py:90,97`, `lhassa/seeds/temple.py:164` |
| **The temple and its actions** | The inner workshop. Eleven recurring maintenance actions are minted by a seed, then run through `temple_run`: resolve the owning monk, hand the work down, execute it as that monk, and deliver the result back up. A table maps 13 actions to their monk; an unmapped one falls back to the department itself. Deterministic and $0. | Runs today | `lhassa/seeds/maintenance.py:57`, `lhassa/actionpack/_temple.py:98`, `lhassa/org/temple.py:100,144,230` |
| **Brains and topology** | A tree of brains (`BrainNode`: id, role, department, parent, skills, limits) with a single root, validated before it is saved. Managed with `lhassa org` and the dashboard; permissions by role (`rbac`); deterministic routing by keyword. | Maintained, frozen | `lhassa/org/topology.py:59,135`, `lhassa/org/management.py`, `lhassa/org/rbac.py`, `lhassa/org/coordinator.py:355` |
| **Standing brains** | A project gets its review brains attached automatically from an organisation template (five templates: code review, bug investigation, refactor and migration, incident response, software factory). An attach that is not provably read-only asks the owner first. | Maintained, frozen | `lhassa/actionpack/_standing.py:51,116`, `lhassa/org/templates.py:59`, `lhassa/security/approval.py:197` |
| **Flows** | A work-flow graph editor and engine: `trigger`, `task`, `gate`, `output`, `branch`, `loop`, `wait` and `subflow` nodes, with retries, durable resumable runs and four starter templates. | Runs today (model steps stay offline unless `LHASSA_ORG_LIVE=1`) | `lhassa/flows/model.py:41`, `lhassa/flows/engine.py`, `lhassa/flows/durable.py`, `lhassa/flows/templates.py:234` |
| **`delegate_flow`** | Runs a flow *through* the hierarchy: find the owning department, compute the command path from the root, log one deterministic delegation episode, then execute. | Maintained, frozen | `lhassa/org/delegate.py:153,207` |
| **Deliver** | The way back up: a finished work product (and optionally a file) travels from the originating brain through every brain on the chain to the owner, one audit episode per hop. | Maintained, frozen | `lhassa/org/deliver.py:133,230` |
| **Skills and the curator** | Skills are `SKILL.md` folders (frontmatter plus instructions) that can be assigned to brains. The curator is a deterministic sweep: unused skills go active, stale (30 days), archived (90 days), with a backup first; nothing is ever deleted; pinned skills are exempt. | Runs today | `lhassa/skills/store.py:129,384`, `lhassa/skills/curator.py:233` |
| **Relationships, sharing, templates** | Typed edges between brains beyond the tree (`reads`, `notifies`, `reviews`, `collaborates`, `shares`); sharing of skills, flows, templates and knowledge across instances through an explicit grant; and the organisation templates above. | Maintained, frozen | `lhassa/org/relationships.py:58`, `lhassa/org/sharing.py:66`, `lhassa/org/templates.py:59` |
| **Monitor and watcher** | A monitor brain that reads failures, approvals and health signals, and a watcher process that diffs them and reports only what changed. A systemd unit ships for the watcher. | Maintained, frozen | `lhassa/org/monitor.py:610`, `lhassa/org/watcher.py:671`, `scripts/systemd/lhassa-monitor.service` |
| **Phase 7 (the organisation layer)** | All of the `lhassa/org` package above. Frozen on 2026-08-30 so it would stop absorbing build time, it returns to scope under the 2026-11-24 meaning: understanding that organisations exist and have roles. | Maintained, frozen; the multi-organisation extension is planned, not built | [doc/decisions.md](doc/decisions.md) |

## What exists and what is planned

Everything in the first column runs today, is in this repository and is covered
by tests. The second column is planned: not built, not promised for any date.
The temple, brains, flows and skills above are part of "exists"; this table is
about the governance side that sits on top of them.

| Exists today | Planned |
|---|---|
| The do-and-sleep loop and the deterministic $0 plane (heartbeat, watchlist, reflexes, monitor, digest) | An offline pipeline that summarises the history and keeps what matters |
| Layered memory: typed facts, working cache, semantic retrieval, FTS5 recall over past episodes | Power policy by context that acts (today a read-only advisor only suggests a profile; only the opt-in `auto_cool` switches the machine to its emergency cooling mode) |
| Security: deny-by-default allowlist, quarantine for self-written code, Ed25519-signed tasks, approvals, append-only log | A queue for non-vital work, so the machine is not burned on it |
| Swappable model providers (several hosted, one local) and harness adapters (`opencode`, `claude`, `codex`) | Access challenges: an external agent asking for a restricted folder is questioned, not silently allowed or denied |
| Capability packs: `api`, `bench`, `calendar`, `cv`, `research`, `telegram`, `tui`, `voice`, `observe`, `ledger`, `council` | Training and distillation of Lhassa's own models |
| History: an append-only run recorder (`lhassa/record`, `lhassa/harness/recorder.py`) and the agent audit ledger (`lhassa-ledger`) | Several machines reporting to one central server |
| Deterministic pre-flight review: `lhassa review`, git hooks and a Claude Code hook | Organisations as first-class entities: several of them, with roles inside each and members that can be tasks, agents or applications, beyond today's single tree of brains |
| Read-only observers (`lhassa-observe`: system, Sway, shell, files), off until you configure them | |
| A read-only power advisor: it suggests a profile from context (load, active app class, battery, temperature) and reports how often you agree; it never changes the profile unless you opt in to `auto_cool`, which only applies the emergency `cool` mode when the CPU is critically hot (off until configured) | |
| A status-bar widget for Waybar | |
| Approval queue maintenance: unanswered self-proposals expire by age or by cap, without counting as a decision | |
| A measured benchmark of small local models on the task suite ([doc/small-models.md](doc/small-models.md)) | |
| The `research` pack, with an adoption protocol that needs two approvals | |
| The `council` pack: Council's tasks, events, notes and circle reminders in my digest and Waybar widget, and governed capture back into it (reads and low-risk writes allowed and audited, anything else parks in the approvals queue); needs Council 0.12.1 for circles ([doc/council.md](doc/council.md)) | |
| A secret store for other services' tokens: `LHASSA_SECRET_<NAME>` in the environment, or a 0600 file under `~/.lhassa/secrets` (`LHASSA_SECRETS_DIR`); never in a config file, never logged ([doc/security.md](doc/security.md)) | |
| MCP client headers: a `url` server in `mcp.json` can send headers whose values name a secret as `${secret:<name>}`; a literal credential header is refused and a missing secret fails the call ([doc/configuration.md](doc/configuration.md)) | |

**Frozen, not deleted:** voice, the terminal UI, calendar and cv get no new
investment. They stay in the tree, tested, and get bug fixes. Telegram stays as
it is.

## What I am, and am not

My code is public (this repo, AGPL-3.0) because it is the reference
implementation of this design and the evidence source for my research. I am not
offered as a hosted product or a service for other people; if you run your own
instance, you get exactly what my author gets, nothing rented, nothing managed.

I am, on purpose, **not** a few things:

- **not a personal assistant**: my job is to observe, record, review and
  govern, and to help you decide; conversation is one door among several;
- **not a hosted service**: I live on your disk, not someone else's cloud;
- **not plug-and-play magic**: I need a model to think with (one API key, or a
  fully local model); nothing is rented from this project, because there is no
  service behind me;
- **not a framework to build on**: I am a complete, opinionated runtime, not a
  toolkit of parts.

If "local, auditable, and $0 by default" is a trade you find interesting, my
code is here to read, run and fork.

## Why Lhassa

| | |
|---|---|
| **A routine day costs $0** | The heartbeat beats ~720 times a day; a deterministic plane (watchlist, reflexes, actions, monitor, digest, org routing) answers almost all of it without touching a model. From the author's real ledger, July 4, 2026: ~720 wake-ups, **5** metered thinks, **$0.0031**. |
| **Subscriptions before APIs** | When it does think, it walks your already-paid CLI subscriptions (`claude` / `codex` / `opencode`) before spending a metered API cent. A budget router, a soft brake at 80% and a kill-switch guard whatever remains. |
| **It forges its own hands** | Repetition is detected with $0 SQL over its episode log; the brain writes the tool (and its test) that replaces the repeated spend. Self-written code runs **only in quarantine** until it passes the four gates and you approve its graduation. Tools that stop earning their keep are retired. |
| **From one brain to an org** | The same core scales from one brain to a hierarchy of brains: departments, a temple of monks, command chains, a monitor that is always listening for $0, deterministic routing, flows, skills, and an audit episode on every delegation. See [the temple, the brains and the flows](#the-temple-the-brains-and-the-flows). |
| **History you can audit** | Harness runs are recorded by an append-only, crash-safe JSONL recorder (metadata by default, `0600`), and an agent audit ledger keeps what every agent spent and touched. A never-keep policy withholds sensitive paths and fails closed. |
| **Review before it leaves** | `lhassa review` checks commit messages, authorship, added lines and text against fixed rules (AI attribution, secrets, em dashes, configured names). No model, same input and same findings, milliseconds. It runs from git hooks and a Claude Code hook. |
| **It watches, read-only** | Observers record resource use, Sway focus, shell commands and file events into the history. Nothing acts on the system, nothing touches the network, and nothing runs until you switch it on. |
| **Governed by construction** | Deny-by-default action allowlist, Ed25519-signed tasks, trust that only degrades, human-in-the-loop approvals with an autonomy knob that is *earned*, and an append-only episode log: every decision it made, auditable. |
| **Small models, measured** | A task suite (classify, summarise, route, policy, extract) with objective verifiers, and a reproducible measurement of small local models against it. Results, including where they fail, are in [doc/small-models.md](doc/small-models.md). |
| **No lock-in** | Two swap axes (a `ModelProvider` to think, a `HarnessAdapter` to act) behind registries; every capability drops in as a plugin without editing core. Swap the model, keep the record. |
| **It remembers, in layers** | Typed facts with contradiction handling, a working cache, semantic retrieval, and FTS5 recall over its own past episodes. |
| **Research with a protocol** | The `research` pack keeps evidence in custody and turns a finding into a product change only through two approvals, a gate and a recorded rollback. |

## A day in my life

What "ambient at $0" looks like, tick by tick. A composite day, not a log:

```
07:58  heartbeat. Watchlist quiet, nothing due. $0.
08:00  the morning check-in goes out on Telegram, built deterministically
       from state already on disk. $0.
10:14  you ask me something. FTS5 recall pulls two past episodes into
       context before I think; one subscription CLI call, $0 metered.
11:03  a repo I watch gets a commit; the repo_changed reflex syncs it.
       No judgment needed. $0.
13:40  my monitor, the always-on ear, sees a new failure episode and names
       it in a Telegram alert: what failed, not just how many. $0.
14:03  daily maintenance runs through the temple: the guardian distils
       memory, the oracle scans for repetition, the synchronizer syncs
       the calendar. Stale skills are curated (never deleted; archived,
       with a backup). $0.
16:30  you push. `lhassa review` checks the range for AI attribution,
       secrets and em dashes before it leaves. Same input, same findings.
19:04  I propose: "Make 'responder' automatic; repeated x41, $0.26 spent
       on it so far." Your call, one tap.
21:00  the evening check-in. The wheel turned all day; the ledger
       barely moved.
```

## I forge my own hands

Code I write for myself earns trust the way a pilgrim earns altitude: one gate
at a time, no shortcuts.

1. **detected**: $0 SQL finds a pattern you keep paying for;
2. **written**: my routine model authors a candidate tool *and its test*;
3. **quarantined**: it runs only inside the strongest sandbox available
   (`unshare`/`firejail`/`bwrap`), no network, scrubbed env;
4. **gated**: segura → correcta → mejor: objective verifiers, never an LLM
   judging an LLM;
5. **graduated**: a human approves; the API refuses (409) anything that
   skipped the gates;
6. **retired**: tools that stop earning their keep are removed the same
   audited way.

The same discipline extends to orchestration: with PTC (Programmatic Tool
Calling), one think can write a Python script that drives many deterministic
actions over an RPC socket; inside the same quarantine, every call re-checked
against the same allowlist.

---

## Quickstart

Running Lhassa in about two minutes, no systemd, no Docker:

```bash
git clone https://github.com/Sadriica/Lhassa.git
cd Lhassa
make quickstart
```

`make quickstart` resolves the venv (`uv sync`: core only, no capability packs, no dashboard build yet;
add them later with `uv sync --all-packages`),
makes sure a `.env` exists, and checks whether it can find a brain to think
with. **Bring your own**: either a free/cheap API key (**[Groq's free
tier](https://console.groq.com)** is the easiest start; Anthropic/OpenAI/
OpenRouter/Cerebras all work too, one key is enough) dropped into `.env`, or go
**fully local and $0** with **[Ollama](https://ollama.com)**: no key at all.
Re-run `make quickstart` once you've added one; it'll tell you what's next:
`uv run lhassa onboard` (a short questionnaire that seeds its first facts about
you) and then `uv run lhassa`: you're talking to it.

First things to try:

- just talk to it, plain language, no special syntax
- `lhassa memory <query>`: search its durable facts
- `lhassa memory graph <term>`: what it knows about a term, from facts and past episodes ($0)
- `lhassa capabilities`: what's wired, what's on/off

Want it **always-on**: a heartbeat that keeps ticking while you sleep,
Telegram, systemd + Docker? That's the next section below
(`bash scripts/install.sh`), or the full walkthrough in
[`doc/install.md`](doc/install.md).

No clone yet, on a totally fresh machine? A single command handles the clone,
`uv` and the `lhassa` shim for you:

```bash
curl -fsSL https://raw.githubusercontent.com/Sadriica/Lhassa/main/scripts/get-lhassa.sh | bash
```

Details and flags: [`doc/install.md`](doc/install.md#one-command-install).

---

## Full install (always-on)

### Supported platforms

| | Platform | What that means |
|---|---|---|
| **Tier 1** | **Linux** | The platform Lhassa is developed and deployed on. Full CI (Python suite, lint, dashboard E2E). Every surface works: systemd units, the `unshare`/`firejail`/`bwrap` quarantine, `notify-send` toasts, `/proc` readings. |
| **Tier 2** | **macOS (Apple Silicon)** | The Python suite and lint run in CI. The brain, the CLI, the API/dashboard, Telegram and the local-model path (Ollama + local embeddings, which are plain HTTP) all work. Anything touching the host is best-effort; see the caveats below. |

Windows is not a supported tier; parts of the code path handle it, none of it is tested.

**macOS caveats, stated plainly:**

- **The tool forge and PTC need a sandbox.** Lhassa's quarantine prefers
  `unshare`/`firejail`/`bwrap`, none of which exist on macOS; it falls back to
  `sandbox-exec`. When no sandbox is available at all, an unsandboxed run is
  **refused** rather than downgraded; model-written code never executes
  unconfined. On Linux the pre-existing warn-and-proceed behaviour is unchanged.
- **Memory pressure is not the same number.** macOS accounts compressed,
  purgeable and wired pages differently, so the `vm_stat`-derived figure is
  reported with its source named and flagged as not comparable to Linux's
  `/proc/meminfo` arithmetic. It is not presented as the same metric.
- **Service health is approximate.** `launchctl` reports a job's *last exit
  status*, not a persistent failed state the way a systemd unit has one. Only
  `com.lhassa.*` labels are considered.
- **launchd agents** live in [`scripts/launchd/`](scripts/launchd/) and mirror
  `scripts/systemd/`; that directory's README documents where the mapping is
  approximate rather than equivalent.
- **Voice** (microphone capture) is the least portable surface and is untested
  on macOS.

### Requirements

System dependencies (install these first):

- **[`uv`](https://docs.astral.sh/uv/)**: the Python toolchain (`uv sync` resolves the venv). Required.
- **`node` + `npm`**: build the React/Vite dashboard (`npm ci && npm run build`). Required for the dashboard.
- **`docker`**: only for the containerized path / the installer smoke test (skip with `--no-docker`).
- **`tectonic`** *(optional)*; the LaTeX engine that compiles a tailored CV `.tex` into a PDF. Without it, the CV bridge falls back to sending the raw `.tex`.
- **`ccusage`** *(optional)*; cross-harness LLM-spend CLI for the dashboard's cost panels. Install user-level with `npm install -g --prefix ~/.local ccusage`.

The subscription CLIs (`claude` / `codex` / `opencode`) are optional and need **no API key**: install whichever you use.

### One-command install (always-on Linux)

```bash
cd Lhassa
bash scripts/install.sh
```

Preflights `python3`/`uv`/`docker`, runs `uv sync --all-packages --extra runtime`, builds the dashboard, builds
and smoke-tests the Docker image, installs the systemd **user** units (app +
heartbeat + health timer + the always-on `$0` monitor watcher, plus the Telegram
poller if a token is set), and enables boot lingering. Dashboard then lives at
**http://127.0.0.1:7766**. Full details and flags: [`doc/install.md`](doc/install.md).

### CV pipeline bootstrap

On a fresh machine, seed the "Impossible-to-reject CV" work-flow with:

```bash
lhassa seed list       # list the registered seeds
lhassa seed apply cv       # recreates the interns department + the CV work-flow
lhassa seed apply personal # creates the personal department + morning/evening flows
```

Then drop your real CV at `~/.lhassa/cv/cv_largo.tex` (or set `LHASSA_CV_DIR`).
Install the optional `tectonic` dep to get a compiled PDF instead of raw `.tex`.

### Developer path

```bash
make install   # uv sync --all-packages --extra runtime (voice runtime) + build the dashboard (first time)
make run       # voice pipeline + API server + scheduler (uv run python main.py)
make dev       # same, with LHASSA_DEBUG=1 LHASSA_LOG_LEVEL=DEBUG
make test      # pytest over core + every pack, dev extra (integration tests excluded)
make test-integration  # live-CLI and on-disk-DB tests; slower, may spend a little real budget
make cov       # coverage baseline, HTML report in htmlcov/
make lint      # ruff
make dashboard # rebuild the React/Vite dashboard
make check     # validate the environment, no API calls
```

### Docker

```bash
cp .env.example .env          # fill in the keys you use
docker compose up -d          # api + heartbeat roles
# opt-in roles: docker compose --profile telegram up -d  (and --profile monitor)
docker compose logs -f lhassa
```

One image, `LHASSA_RUN` selects the role (`api` / `heartbeat` / `telegram` /
`monitor`); `telegram` and `monitor` are compose profiles, off by default. All state lives under `/data` (`HOME=/data`). Lhassa runs on a
laptop today and is built to run unchanged on a small VPS: details and the
portability audit live in [`doc/deployment.md`](doc/deployment.md) and
[`doc/portability.md`](doc/portability.md).

---

## Surfaces

### CLI (`lhassa`)

One door among several is a **chat** turn through Lhassa's tool-calling loop,
themed in the Lhasa palette (gold / red / white / green, prompt `lhassa ›`):

```bash
lhassa "summarize this repo"        # one-shot from an argument
echo "data" | lhassa                # one-shot from piped stdin
lhassa                              # interactive REPL (TTY)
lhassa "..." --json                 # machine-readable {response, model, tokens, cost}
lhassa code "add a --json flag"     # an AGENTIC task via a local CLI (reads/edits files)
```

`lhassa code` hands the task to a real agentic CLI (`claude` / `codex` /
`opencode`, on your subscription, no API key; `--cli` to choose) that can edit
files and run tools in the current directory, streaming live.

Subcommands (most are offline against the local brain DB, each supports `--json`):

| Command | What it does |
|---|---|
| `code <task>` | Run an agentic coding task through a local AI CLI (subscription, no key) |
| `status` / `overview` | The whole brain at a glance (brains, skills, approvals, cost, health) |
| `watch` | Tail recent activity (`--once` for one frame) |
| `report [--days N]` | Cost/usage summary (gateway ledger + optional ccusage) |
| `memory <query>` | Search durable facts (substring or tag); `memory add`, `graph`, `entities`, `reindex` |
| `knowledge ingest/search/clear` | Index and search your own documents (knowledge roots), offline |
| `tools` | List self-written tools and their gate/usage state |
| `approvals` / `approve <id>` / `deny <id>` | The HITL approval queue (feeds the autonomy knob) |
| `fleet` | Known machines, last check-in, desired state |
| `capabilities` (alias `doctor`) | What is wired + what is on/off (LLM-free) |
| `version` | Version, runtime, key toggles |
| `serve` | Run the dashboard + REST API |
| `beat` | Run one heartbeat tick (deterministic, $0) |
| `config get/set/list` | Runtime settings → `~/.lhassa/settings.env` (see below) |
| `setup` / `onboard` | The one-command wizard from a fresh clone; a short questionnaire that seeds the first facts |
| `tui` | The Textual terminal dashboard (eight tabs, direct DB reads; the `lhassa-tui` pack) |
| `org …` | Manage the brain hierarchy (1..N brains) |
| `skills …` | Manage first-class skills (create/assign/recommend/…) |
| `flow …` / `flows …` | Author, run and follow work-flows; the flow-templates gallery |
| `project …` / `task …` | Projects (workspaces) and tasks (standing goals, scheduled actions) |
| `seed …` | Apply reproducible bootstrap seeds (`cv`, `digest`, `maintenance`, `temple`, `research`, `personal`) |
| `calendar …` / `artifacts …` / `share …` | Calendar feeds, the artifact registry, cross-instance sharing |
| `review …` | Deterministic pre-flight review of a commit range, a message or a text file (no model); `--strict` for a non-zero exit |
| `observe …` | The read-only observers: `run`, `status`, `example-config` (`lhassa-observe` pack) |
| `bench …` / `research …` / `integrity …` / `utility …` | LhassaBench, the research line, conformance contracts, the utility tribunal |

`lhassa config set llm_provider claude` switches the **chat provider** live;
`lhassa org apply software-factory` adopts a use-case org chart;
`lhassa skills assign code-review backend` gives a brain a skill. The full
reference with every flag and example is in **[`doc/cli.md`](doc/cli.md)**.

### Telegram bot

Inbound/outbound over the Bot API, credential-gated (no token → no network).
LLM-free commands: `/start`, `/help` (lists registered commands live), `/status`,
`/approvals` (each pending decision described in plain words; what it is, how
old, what approving does), `/approve` / `/deny`, `/recall <text>` (FTS5 search
over the brain's own past episodes), `/watch` / `/unwatch` / `/watches`, `/goal`,
`/today`, `/tomorrow`, `/remind <what> <when>`, `/event`, `/calendar`,
`/knowledge`, `/memory`, `/idea <text|link>`, `/temple`, and `/checkin <text>`
for the personal digest thread; `/help` is the authoritative list. Free-text messages are
answered by a tool-less brain think; the chat door can pin its own fast
provider (`telegram_provider`) while heavier work stays on the heartbeat seat;
over the routine **fallback chain** (`opencode → claude → codex → cloud`). The
twice-daily check-in digest arrives in Lhassa's first-person voice ($0
deterministic template, optional model re-voicing via `digest_style=persona`);
with `LHASSA_DIGEST_PERSONAL_CHECKIN=1` it also asks a morning/evening personal
question and captures your next Telegram reply as a daily check-in.

### Dashboard

A React/Vite dashboard served by the FastAPI app on **:7766**, in the Lhasa
identity (warm gold, a stupa mark). Sections, grouped in the nav rail:
**Command** (Overview, Inbox, Run task: launch an agentic local-CLI task and watch it
stream); **Autonomy** (Watchlist, Flows: an n8n-style work-flow editor wiring
`trigger → task → gate → output`, Flow runs, Projects, Approvals); **Capability**
(Capabilities, Actions, Skills, Brains: the Flow/Tree/Templates editor with the typed
**relationship overlay** drawn as dashed per-kind edges, Knowledge); **Operations**
(Artifacts, Research, Integrity, Readiness, Calendar, Postulaciones, Analytics,
Activity with full-text search over the episode log); and **System** (Settings, the
editable runtime knobs). The LLM ledger/limits, approvals and
tools/quarantine surface here too. WebSocket fan-out at `/ws` streams live events
(including the agentic run tokens).

The same FastAPI app exposes the REST surface. Beyond the brain/LLM/approval routes
it includes `/api/org/*` (topology · brains · route · templates · **relationships**),
`/api/flows[/{id}[/run]]` (the work-flow editor), `/api/episodes/search` (FTS5
recall), and `/api/code` (+ `/clis`, `/runs`: the agentic local-CLI door).

### Voice (opt-in, frozen)

Frozen: no new investment, kept and tested. Wake-word → Deepgram STT → brain → Cartesia TTS pipeline (pipecat). Off by
default; needs `LHASSA_VOICE_ENABLED=1`, audio devices, and the speech keys. The
always-on services run **API-only** (no audio).

---

## Capability packs

Core (the `lhassa` distribution) runs on its own; each larger capability ships
as an optional **pack** in `packages/lhassa-<name>/`, discovered through the
`lhassa.plugins` entry-point group. Core never imports a pack: with a pack
absent, its commands print an install hint and the dashboard hides its
sections. The contract is in [`packages/README.md`](packages/README.md).

| Pack | Adds | Tests |
|---|---|---|
| `lhassa-api` | FastAPI REST/WebSocket server, `lhassa serve`, the dashboard host | 141 |
| `lhassa-bench` | LhassaBench fixtures and runner, the small-model task suite, `lhassa bench` | 128 |
| `lhassa-calendar` | ICS feeds, the master-calendar reconcile, `lhassa calendar`, `calendar_sync` (frozen) | 177 |
| `lhassa-council` | Council (tasks, events, notes) over a scoped token and remote MCP: digest and Waybar lines, governed capture, `lhassa council` | 160 |
| `lhassa-observe` | read-only observers (system, sway, shell, files) that write to the history, `lhassa observe` | 62 |
| `lhassa-ledger` | standalone, stdlib-only agent audit ledger: the `ledger` CLI, the never-keep policy, Claude Code and Hermes adapters | 94 |
| `lhassa-cv` | the CV work-flow, `/cv`, the Postulaciones panel, `lhassa seed apply cv` (frozen) | 65 |
| `lhassa-research` | `/idea` intake, evidence custody, note drafts, `lhassa research` (active again) | 35 |
| `lhassa-telegram` | Bot API client, the poller (`python -m lhassa.telegram.poller`), the notify channel | 40 |
| `lhassa-tui` | the Textual dashboard, `lhassa tui` (module `lhassa.tui`; frozen) | 40 |
| `lhassa-voice` | the wake-word/STT/TTS pipeline; heavy deps behind its `runtime` extra (frozen) | 9 |

```bash
uv sync --all-packages                   # core + every pack
uv sync --all-packages --extra runtime   # the same, plus the voice runtime (pipecat, torch)
uv sync --package lhassa-tui             # core + one pack
uv sync                                  # core alone (what `make quickstart` does)
```

## Configuration

Everything is env-driven; a gitignored **`.env`** (copy from `.env.example`)
holds secrets; never commit it. A second file, **`~/.lhassa/settings.env`**, holds
runtime overrides written by `lhassa config set` / the dashboard Settings panel; it
is loaded *after* `.env` (override on) and never holds secrets. The most relevant
`LHASSA_*` knobs:

| Group | Vars |
|---|---|
| **Chat (CLI/voice/agent)** | `LHASSA_LLM_PROVIDER` (groq/anthropic/openai/openrouter/cerebras/ollama **or** the local CLIs claude/codex/opencode), `LHASSA_MODEL` |
| **Heartbeat / opencode** | `LHASSA_HEARTBEAT_PROVIDER` (auto/local/cloud/opencode/claude/codex), `LHASSA_OPENCODE_BIN`, `LHASSA_OPENCODE_MODEL` |
| **Telegram chat seat** | `LHASSA_TELEGRAM_PROVIDER` (auto/default/claude/codex/opencode/local; the chat door's own fast provider) |
| **TUI** | `LHASSA_TUI_THEME` (auto/dark/light; `lhassa tui`'s palette; auto detects via `COLORFGBG` then an OSC 11 probe) |
| **Local / fallback chain** | `LHASSA_LOCAL_MODEL_URL`, `LHASSA_LOCAL_MODEL`, `LHASSA_FALLBACK_PROVIDERS` (default `claude,codex,default`) |
| **Cost / router** | `LHASSA_ROUTER`, `LHASSA_MODEL_CHEAP`, `LHASSA_MODEL_SMART`, `LHASSA_LLM_DAILY_TOKEN_BUDGET`, `LHASSA_KILL_SWITCH` |
| **Telegram** | `LHASSA_TELEGRAM_BOT_TOKEN`, `LHASSA_TELEGRAM_CHAT_ID`, `LHASSA_TELEGRAM_POLL` |
| **Digest** | `LHASSA_DIGEST_HOUR_MORNING/EVENING`, `LHASSA_DIGEST_STYLE` (plain/persona), `LHASSA_DIGEST_LANGUAGE`, `LHASSA_DIGEST_PERSONAL_CHECKIN` |
| **Memory** | `LHASSA_MEMORY_LAYER4`, `LHASSA_EMBEDDING_MODEL`, `LHASSA_MEMORY_SEMANTIC_TOPK`, `LHASSA_MEMORY_DISTILL_ENABLED` |
| **Monitor** | `LHASSA_MONITOR_ENABLED`, `LHASSA_MONITOR_IDLE_INTERVAL`, `LHASSA_MONITOR_FAILURE_WINDOW_H` |
| **Skills curator** | `LHASSA_SKILL_STALE_DAYS` (30), `LHASSA_SKILL_ARCHIVE_DAYS` (90) |
| **Utility tribunal** | `LHASSA_UTILITY_PINNED`, `LHASSA_UTILITY_DORMANT_DAYS` (30), `LHASSA_UTILITY_GRACE_DAYS` (14), `LHASSA_UTILITY_CAPABILITY_GRACE_DAYS` (30) |
| **Integrity** | `LHASSA_INTEGRITY_ENABLED` (on), `LHASSA_INTEGRITY_INTERVAL` (3600 s) |
| **Guardrails / routes** | `LHASSA_ALLOW_PERSISTENT_SHELL` (opt in to the persistence tier of shell commands), `LHASSA_ROUTES_FILE` (approved `mint_route` entries, default `~/.lhassa/routes.json`) |
| **Privacy** | `LHASSA_PSEUDONYMIZE_REMOTE` |
| **Org / topology** | `LHASSA_ROOT_ADMIN`, `LHASSA_ORG_ROLE`, `LHASSA_ORG_DEPARTMENT`, `LHASSA_ORG_DEPARTMENTS`, `LHASSA_ORG_TOPOLOGY_FILE`, `LHASSA_ORG_RELATIONSHIPS_FILE`, `LHASSA_ORG_LIVE` |
| **Work-flows** | `LHASSA_FLOWS_FILE` (the work-flow graph store; runs are offline/stubbed unless `LHASSA_ORG_LIVE`) |
| **Plugins / channels** | `LHASSA_PLUGINS_DIR`, `LHASSA_NOTIFY_CHANNELS` |
| **Harnesses / tools** | `LHASSA_HARNESS`, `LHASSA_AGENT_BACKEND`, `LHASSA_AGENT_DIR`, `LHASSA_TOOLS_REPO_DIR` |
| **Voice** | `LHASSA_VOICE_ENABLED`, `LHASSA_STT_LANGUAGE`, `LHASSA_MIC_NAME`, `LHASSA_VOICE_ID` |
| **Identity / API / CLI** | `LHASSA_INSTANCE_ID`, `LHASSA_API_HOST`, `LHASSA_API_PORT` (7766), `LHASSA_CLI_LOG_LEVEL` |
| **Provider keys** | one is enough, auto-detected: `GROQ_API_KEY` / `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` / `OPENROUTER_API_KEY` / `CEREBRAS_API_KEY`; voice adds `DEEPGRAM_API_KEY` + `CARTESIA_API_KEY`. The CLI providers `claude` / `codex` / `opencode` need **no key**: they run on your subscription. |

See [`.env.example`](.env.example) for the full list with defaults and comments.

---

## Architecture

Brain state lives in `~/.lhassa/` (`brain.db`, `chica.db`, `llm_gateway.db`,
`backups/`, Ed25519 keys, `settings.env`, `org.json`, `relationships.json`,
`flows.json`, `skills/`, `plugins/`, `tools/`, logs). The codebase is layered; infra → spine →
interfaces → adapters → shells; and the layering is enforced by an
architecture-guard test. For the layer map, the data dir, the phase history (0–7; Phase 7, the org layer with the temple, the brains and the flows, is maintained but gets no new features since 2026-08-30; its multi-organisation extension returns as planned work, see the 2026-11-24 entry in the decisions log),
and the do-and-sleep / provider-harness / org-tree diagrams, read
[`doc/architecture.md`](doc/architecture.md). For the full spec read
[`doc/lhassa-brief.md`](doc/lhassa-brief.md); the running decisions log is
[`doc/decisions.md`](doc/decisions.md); the narrative voice book is
[`doc/narrative.md`](doc/narrative.md).

| Document | Contents |
|---|---|
| [doc/README.md](doc/README.md) | The docs index; start here, organized by reader intent |
| [doc/getting-started.md](doc/getting-started.md) | Install → first heartbeat → Telegram → dashboard, step by step |
| [doc/concepts.md](doc/concepts.md) | The ideas: do-and-sleep, the two seats, memory layers, the org |
| [doc/security.md](doc/security.md) | The sovereignty model: allowlist, signed tasks, quarantine, gates |
| [doc/telegram.md](doc/telegram.md) | The operative day over Telegram; commands, digest, /cv |
| [doc/architecture.md](doc/architecture.md) | Current high-level overview (layers, data dir, phases, diagrams) |
| [doc/review.md](doc/review.md) | `lhassa review`: rules, hooks, configuration |
| [doc/observe.md](doc/observe.md) | The read-only observers and the never-keep policy |
| [doc/waybar.md](doc/waybar.md) | The status-bar widget |
| [doc/small-models.md](doc/small-models.md) | Small local models, measured on the task suite |
| [doc/research.md](doc/research.md) | The research line and the adoption protocol |
| [doc/cli.md](doc/cli.md) | CLI reference; every `lhassa` subcommand, flags and examples |
| [doc/architecture-layers.md](doc/architecture-layers.md) | The modularity guard; layers + forbidden import directions |
| [doc/lhassa-brief.md](doc/lhassa-brief.md) | The implementation spec (Spanish) |
| [doc/decisions.md](doc/decisions.md) | Running decisions log (phase by phase) |
| [doc/narrative.md](doc/narrative.md) | The narrative & voice book (flag, pillars, tone, vocabulary) |
| [doc/install.md](doc/install.md) | One-command always-on Linux install |
| [doc/deployment.md](doc/deployment.md) | Docker image, Compose roles, portability |
| [doc/portability.md](doc/portability.md) | The VPS-portability audit (couplings, status, blockers) |

---

## Development

```bash
uv run --all-packages --extra dev python -m pytest  # the test suite (== make test)
uv run --all-packages --extra dev python -m ruff check . # lint (== make lint)
cd dashboard && npm run build             # rebuild the dashboard (== make dashboard)
```

`tests/test_architecture.py` is a dependency-free guard that fails on any new
layer-crossing import; keep the layering clean (see
[`doc/architecture-layers.md`](doc/architecture-layers.md)). CI runs on pushes and
PRs via [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

---

## Status & honesty

I am a young project with one demanding first user: my author. What the table
near the top lists as existing runs today and is covered by about 3,400 tests;
what is listed as planned is not built and is not promised for any date. I live
on a laptop and am built to move to a small VPS without surgery.

## License

**AGPL-3.0-or-later**, with one additional term under section 7(b); see
[LICENSE](LICENSE).

**What that means if you self-host it.** Run Lhassa on your own machine, for
yourself or inside your company, and you owe nothing: modify it, keep your
changes private, use it however you like. The AGPL's extra obligation is
narrow; it applies **only if you offer Lhassa to other people over a network
as a service**. In that case, those users must be able to get the source of
the version you are running, including your modifications.

The additional 7(b) term requires you to keep the attribution notice
("Lhassa; a Witara project", the license, and a link to the source) visible
wherever the software already shows legal or version information: the CLI, the
API and the dashboard. Nothing more; it grants no rights over the names and
takes away no freedom the AGPL gives you.

**Commercial licensing.** If the AGPL does not fit your situation, a separate
commercial license is possible; contributions are gathered under a CLA (see
[CONTRIBUTING.md](CONTRIBUTING.md)) precisely so that option stays open.

<p align="center"><i>The wheel turns all day; the ledger barely moves.</i></p>
