# Observers (`lhassa-observe`)

Read-only observers that write to Lhassa's history. They look at the machine and
record what they see; nothing acts on the system, nothing touches the network,
nothing needs sudo, and nothing is observed until you switch it on.

```
system  /proc, /sys        -> resource_sample   every 30 s
sway    $SWAYSOCK (IPC)    -> window_focus, workspace_focus
shell   bash/zsh hook      -> shell_cmd
files   inotify (ctypes)   -> file_event        only folders you declare
power   advisor (opt-in)   -> policy_decision, owner_power_change   proposes (cools only with auto_cool)
```

Every event goes through one door, `ObserveWriter`, which applies the never-keep
policy (`lhassa.record.never_keep`) before the event is written and fails closed:
a path or text that touches `~/.ssh`, `~/.lhassa`, `.env`, `*.kdbx`... is replaced
by `<withheld>` with the rule in `withheld`; an event that cannot be evaluated is
dropped. Logs are `0600` JSONL (`lhassa.record.EventLog`), one per observer and
day: `<records_dir>/<instance>/observe/<observer>/<YYYY-MM-DD>.jsonl`
(`records_dir` defaults to `~/.lhassa/records`).

## Turning it on

Nothing runs by default. Either pass flags or write `~/.lhassa/observe.json`
(`LHASSA_OBSERVE_CONFIG` overrides the path; `lhassa observe example-config`
prints a template):

```json
{
  "enabled": ["system", "sway", "shell", "files"],
  "system": {"interval": 30},
  "sway":   {"titles": false},
  "shell":  {"full_command": false},
  "files":  {"folders": [{"path": "~/notes", "recursive": true, "max_depth": 2}],
             "max_watches": 256}
}
```

```bash
lhassa observe run --system --sway          # enable by flag
lhassa observe run                          # whatever the file enables
lhassa observe status [--json]              # what is alive, when each last wrote
```

Flags can enable observers and tune them; folders to watch can only be declared in
the file. A missing or malformed file means "observe nothing".

## The observers

**system.** CPU busy percent (delta between samples), memory and swap use, load
average, temperatures (thermal zones and hwmon, maximum plus a small per-sensor
map), battery percent / status / watts and AC state. Interval 5 s to 3600 s,
default 30 s. Parsers are pure functions over `/proc` and `/sys` text.

**sway.** Subscribes to `window` and `workspace` events on `$SWAYSOCK` (stdlib
socket, `i3-ipc` framing) and records `window_focus` with `app_id` or X11 `class`
and the workspace, plus `workspace_focus`. Window titles are dropped by default,
since they carry private data (mail subjects, file names, URLs); `"titles": true`
or `--sway-titles` keeps them after the privacy scrubber and never-keep. It is the
input for a future power-by-context policy. No `$SWAYSOCK` means inactive, not an
error; a lost connection is retried with backoff (1 s up to 60 s).

**shell.** See below.

**files.** inotify through `ctypes` on the declared folders only (no fanotify, no
eBPF). Events: `create`, `modify` (coalesced to one per 2 s per file), `delete`,
`move`, `overflow`, with the path relative to the declared folder. Bounds: a cap
on watches shared by all folders (`max_watches`, default 256, hard limit 4096);
recursion only when a folder asks for it, up to `max_depth` (default 2, hard limit
8), never through symlinks, skipping `.git`, `node_modules`, `__pycache__`,
`.venv`, `.cache`. A folder or sub-folder covered by never-keep is not watched. A
file whose path is covered keeps its event with `path: "<withheld>"`.

## The shell hook

Technique. A hook cannot start Python for every command, and bash cannot speak
`AF_UNIX` datagrams with builtins alone. So the receiver (inside `observe run`)
listens on two private doors in `$XDG_RUNTIME_DIR/lhassa-observe/` (else
`/tmp/lhassa-observe-<uid>/`; `LHASSA_OBSERVE_DIR` overrides), a directory it
refuses to use unless it is yours and mode `0700`:

* `shell.fifo` (`0600`): the hook writes one line per command with the `printf`
  builtin into a FIFO it opens read-write (`1<>fifo`, which never blocks on a
  missing reader). A line under `PIPE_BUF` is written atomically, so a record acts
  as a datagram. **This is what the bash and zsh hooks use**: no fork, no exec.
* `shell.sock` (`0600`): a real `AF_UNIX` datagram socket carrying the same record,
  for any client that can use one (`socat`, `nc -U -u`, Python).

Record (fields joined by `0x1f`, ended by a newline):
`L1 <shell> <cwd> <exit> <duration_ms> <first-word> <full-line>`. The hook sends
the first word only; `FOO=secret cmd` arrives as `<assign>`, paths keep their base
name, and anything unusual becomes `<other>`. The full line is empty unless you opt
in at both ends: `LHASSA_OBSERVE_FULL=1` in the shell and `"full_command": true`
(or `--shell-full`) in the observer; it is then scrubbed by the privacy module and
withheld if any token touches a never-keep path. The hook stays silent when the
receiver is not running (it checks the receiver's pid file, one `read` and one
`stat` per prompt), so a stopped observer cannot make a prompt block.

The bash hook needs bash 5 or newer (it uses `EPOCHREALTIME` and `EPOCHSECONDS`). On an older bash, such as the 3.2 that macOS ships, it returns quietly without installing anything and the shell is left alone; install a newer bash (for example with Homebrew) to use it.

Install by hand (this project never edits your rc files). In `~/.bashrc`:

```bash
# lhassa observe (interactive shells only; silent when the observer is not running)
source /path/to/your/lhassa/checkout/packages/lhassa-observe/src/lhassa/observe/hooks/observe.bash
```

`lhassa observe hook bash` prints the same text. For zsh, source `observe.zsh`
(`lhassa observe hook zsh`) from `~/.zshrc`; the zsh hook follows the zsh manual
but was not exercised on the development machine (no zsh installed), so test it
before relying on it. Notes: the bash hook installs a `DEBUG` trap (it replaces an
existing one) and prepends/appends to `PROMPT_COMMAND`; bash 5 is recommended
(`EPOCHREALTIME`). Measured cost: about 80 microseconds per command at a burst of
3000 commands per second; measured with 3000 commands piped into an interactive bash.

## Running it as a service

`scripts/systemd/lhassa-observe.service` is a user unit that nothing installs for
you (`scripts/install.sh` skips it). Like the other units it uses the repo default
path `%h/Code/lhassa`, which the install rewrites to your checkout's real location.

```bash
make install-observe          # copies the unit with the path rewritten, then enables it
lhassa observe status
```

With nothing enabled in `observe.json` the service observes nothing and exits, so
configure it first (`lhassa observe example-config`).

For the sway observer the user manager needs `SWAYSOCK`
(`systemctl --user import-environment SWAYSOCK` from your sway config).

## The power advisor (proposes; acts only if you opt in to auto-cool)

An opt-in observer that watches what you are doing and works out which power
profile (`saver`, `balanced`, `performance`, and `cool` in a thermal emergency) it *would* propose, and why. By
default it never changes the profile: the rule engine (`power_advisor.py`) runs no
process, calls no action and writes nothing under `/etc` (a test enforces this). The only
exception is the opt-in `auto_cool` below, which lives in its own module and can only ever
apply `cool`. Your own changes are your decisions; they are
recorded as feedback so that after a trial period a report says where the proposals
were right.

Switch it on in `observe.json` (it is off unless `enabled` is true, and it is not an
entry of the top-level `enabled` list), or pass `--power-advisor` to
`lhassa observe run`:

```json
{ "power_advisor": { "enabled": true, "tick": 30, "categories": { "ide": ["my-editor"] } } }
```

It reuses the readings the `system` and `sway` observers already take when those
run, and uses a small sampler of its own otherwise. Without sway the focused-app
category is `unknown`.

**Inputs** (numbers and a category only): AC or battery and battery percent, the
CPU package temperature, CPU load smoothed over two minutes, the category of the
focused app (from its app id or window class, never its title), and idle time.
Categories: `terminal`, `ide`, `browser`, `video`, `game`, `other`, `unknown`. The
default table can be extended per category in `power_advisor.categories`.

**Rules**, in priority order (thresholds are settings, defaults shown):

| Proposal | When | Hysteresis |
| --- | --- | --- |
| `cool` | package temperature at or above 90 C for 60 s ("thermal relief"); `saver` when the installed `power-mode` has no `cool` mode | none |
| `saver` | battery below 15 % and not on AC | none |
| `saver` | battery below 30 % and not on AC | 10 min |
| `saver` | idle 10 min: smoothed CPU under 10 % and, with sway, no focus change | 10 min |
| `performance` | smoothed CPU above 70 % over 2 min, on AC (or no battery info), package under 85 C, focused app is `ide`, `terminal` or `game` | 10 min |
| `saver` | anything else (normal use; the `default_profile` setting, `saver` unless you change it) | 10 min |

**Why the normal-use proposal is `saver`, not `balanced`.** The first week of
measurement (7 days, 181 events) showed the owner chose `saver` for 12h38m,
`balanced` for 7h03m and `performance` for 3h48m, and that the `balanced`
proposals for "normal use" drew as many disagreements as agreements (of 8 such
proposals the owner agreed 4 times, moved to `saver` 3 times and to `performance`
once). A default the owner keeps overriding is a poor default, so normal use now
proposes `saver`, and `performance` is still proposed under sustained load on AC.
The change is to what is *proposed*; the rule engine still never changes the profile.
Set `"default_profile": "balanced"` (or `"performance"`) in the `power_advisor`
section to restore the old behaviour. The measurement continues for another week
under the new rule so the report can show whether agreement improves.

**`cool` and the thermal rule.** `power-mode cool` is the emergency mode: turbo and
HWP dynamic boost off, a 60 % CPU cap, EPP `power` and the `performance` platform
profile, the same on AC and battery. The profile is `performance` because the
firmware ties its fan curve to it and this laptop exposes no direct fan control, so
it gives the fastest fans while the CPU caps keep the heat low (`saver` keeps turbo and a full cap on AC, so it does not cool
a plugged-in laptop). The thermal rule is checked first and ignores usage, app
category, AC and idle. At start the observer reads `power-mode --help` once (it runs
nothing else, and never as root) and caches whether it lists `cool`; without it the
same rule proposes `saver`. Reinstall `power-mode` and restart `lhassa-observe` to
pick the new mode up.

**Critical heat.** At `thermal_critical_c` (default 98 C) sustained for 30 s
(`thermal_critical_window_s`) the advisor proposes `cool` at once (without waiting for
the 60 s window) and sends one desktop notification through Lhassa's notify channel
(`notify-send`), in the first person and in Spanish when `LHASSA_NOTIFY_LANGUAGE` (or the
digest language) is `es`. The toast names the three busiest programs right now with
their CPU share (percent of one core), read from `/proc` over one second and added
up by process name; it reads names only, kills nothing and says so. It is rate
limited to one per 10 minutes (`notify_every_s`). The history gets a
`thermal_critical` record with the numbers, how many consumers were found and whether
the toast was delivered, never the program names. No toast is possible without a
notification daemon; the proposal still stands.

**Auto-cool (opt-in, off by default).** The thermal protection above only warns. If you
want the laptop to protect itself, set `auto_cool` in the `power_advisor` section:

```json
{ "power_advisor": { "enabled": true, "auto_cool": true } }
```

With it on, when the package holds the critical level (98 C for 30 s) and the active mode
is not already `cool`, the observer applies `cool` through `lhassa action run power_mode
--param mode=cool`, the same governed path the status-bar menu uses (allowlist, review log;
nothing in the observer runs `sudo` or writes `/etc`). That command is started as a
transient user unit with `systemd-run --user`, because the observer's own unit forbids
new privileges and mounts `/etc` read-only, and `power-mode` needs both. The switch is
recorded as an `auto_cool` event (`previous`, `new`, `ok`, a short `result`) and the
same toast says what was done and what the mode was before. A switch that fails is
reported and retried no sooner than two minutes later. To turn it off, remove the key or
set it to `false` and restart `lhassa-observe`.

* **Going back is only suggested.** Once the package has stayed under 80 C for 5 minutes
  (`cool_below_c`, `cool_below_s`) while the mode is `cool`, the proposal becomes the
  mode you had before (the `default_profile` when that is unknown). Nothing switches
  back by itself, and this also applies when you chose `cool` by hand.
* **It does not fight you.** If you change the mode by hand after an auto-cool while the
  package is still warm, auto-cool pauses for 30 minutes (`override_cooldown_s`), unless
  the package passes 105 C (`override_c`). Following the "go back" suggestion does not
  start the pause. The toast says when auto-cool is paused.
* It needs a `power-mode` that lists `cool`; without it nothing is applied and the
  proposal stays `saver`.

Hysteresis: a proposal that differs from the current one is adopted only after it
has held, unbroken, for ten minutes; the thermal and critical-battery cases are
adopted at once. The first proposal after start is adopted at once. The reasons are
short strings built from numbers (`battery 24% off AC`, `idle 11 min`,
`sustained load 81% for 2 min on AC in ide`), never a title or path.

**Events** (log: `<records_dir>/<instance>/observe/power/<YYYY-MM-DD>.jsonl`, `0600`,
every string through never-keep):

| `t` | Fields |
| --- | --- |
| `policy_decision` | `type: "power_suggestion"`, `suggested`, `previous`, `current`, `reasons[]`, `inputs` (`cpu_pct`, `temp_c`, `bat_pct`, `ac`, `app_category`, `idle_s`) |
| `owner_power_change` | `previous`, `new`, `suggestion_at_that_time`, `agreed`, `seconds_since_suggestion`, `reasons[]` |
| `power_heartbeat` | `suggested`, `current`, every 10 min (bounds the time accounting) |
| `thermal_critical` | `temp_c`, `sustained_c`, `current`, `consumers` (a count), `notified`, `auto` (`off`, `applied`, `failed`, `paused`, `unavailable`, `already_cool`, `pending`) |
| `auto_cool` | `type: "power_auto_cool"`, `temp_c`, `previous`, `new: "cool"`, `ok`, `result` (only with `auto_cool` on) |
| `power_advisor` | `state: "start"` or `"stop"` |

Your profile is read every tick from the `# mode:` line of
`/etc/tlp.d/99-power-mode.conf` (no root). The first reading is a baseline; a later
different one is an `owner_power_change`, `agreed` when it equals the proposal you
could see at that moment. The status bar reads
`$XDG_RUNTIME_DIR/lhassa/power-suggestion.json` (see `doc/waybar.md`).

**Report.** `lhassa observe power report [--days 7] [--window-min 10] [--json]`
reads those logs and prints the time spent under each proposal and each of your
profiles, the share of time your profile matched the proposal, the number of your
changes, the percentage that agreed (and how many within `--window-min` of the
proposal appearing), a proposed-versus-chosen matrix, and the most frequent reasons
behind the disagreements. Time across an advisor restart or a gap over 25 minutes is
not counted. It is read only.

## Events

| `t` | Fields |
| --- | --- |
| `resource_sample` | `cpu_pct`, `mem_used_pct`, `mem_avail_mb`, `swap_used_mb`, `swap_pct`, `load1/5/15`, `temp_max_c`, `temps`, `bat_pct`, `bat_status`, `power_w`, `ac` (each present only when readable) |
| `window_focus` | `app_id` and/or `class`, `workspace`, `title` only when enabled |
| `workspace_focus` | `workspace` |
| `shell_cmd` | `shell`, `cwd`, `rc`, `dur_ms`, `cmd`, `line` only when enabled |
| `file_event` | `type`, `root`, `path` (relative), `dir`, `from` (moves) |

Common envelope (from `lhassa.record`): `v`, `run`, `source` (`observe.<name>`),
`seq`, `ts`, `t`.

## Limits and known risks

* The FIFO holds 64 KiB, and a shell that writes into a full FIFO would block on its
  next prompt. Two guards keep that from happening: the hook checks that the receiver's
  pid is alive on every prompt, and the receiver stamps its pid file (`<pid> <epoch
  seconds>`) every 5 seconds from the same loop that drains the FIFO, so a receiver
  that is alive but wedged stops getting records after 30 seconds (about 30 seconds of
  commands, far below 64 KiB). The residual case is a hard crash plus a reused pid
  inside those 30 seconds. An older receiver that writes only the pid is still served
  (no stamp, no check).
* The never-keep verdict is cached for 30 s per string (keyed by `HOME` and the
  extra-rules file), so a rule added while running applies within half a minute.
* The system sampler spends most of its time reading `thermal`/`hwmon` files
  (tens of milliseconds of wall time per sample on the development laptop); it is
  negligible at one sample per 30 s but not free at 5 s.
* Only Linux paths are implemented; elsewhere the observers report `inactive`.
