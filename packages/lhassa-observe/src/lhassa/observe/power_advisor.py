# SPDX-License-Identifier: AGPL-3.0-or-later
"""Power advisor: observes what the owner is doing and *proposes* a power profile.

This module only ever proposes. No code path here changes the profile: it runs no
process, imports no action and writes nothing to ``/etc``. What the thermal protection
does outside (reading ``power-mode --help``, the toast, and the opt-in auto-cool) is in
``power_effects.py`` behind the small ``Effects`` interface, which this module only calls. The owner's own
changes (read from the ``# mode:`` line that ``power-mode`` leaves in the TLP
drop-in, no root needed) are recorded as feedback, because they are the owner's
decision and the measure of how good the proposals are.

Two layers:

* :class:`PowerAdvisor` is a pure, deterministic rule engine (no I/O, no clock of
  its own). Inputs: AC and battery percent, package temperature, CPU load
  smoothed over a short window, the category of the focused app and idle time.
  Output: a profile (``saver``, ``balanced``, ``performance``, or ``cool`` in a thermal
  emergency when ``power-mode`` supports it), the reasons, and
  the events to record.
* :class:`PowerAdvisorObserver` feeds it from the samples the system and sway
  observers already take (or from a sampler of its own when those are off),
  polls the profile file, writes the events through the never-keep gate and
  publishes a tiny JSON for the status bar.

Privacy: the only thing kept about the focused app is its *category*, looked up
from the app id or window class. Window titles are never seen here, and no app id,
path or title reaches the log or the JSON.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from lhassa.observe.power_effects import Effects, NullEffects, critical_message
from lhassa.observe.system import SystemSampler
from lhassa.observe.writer import ObserveWriter
from lhassa.record import WITHHELD, withheld_rule_in_text

PROFILES = ("saver", "balanced", "performance")
COOL = "cool"                      # emergency cooling; proposed only on a thermal emergency
MODES = PROFILES + (COOL,)         # everything power-mode can report in its ``# mode:`` line
CATEGORIES = ("terminal", "ide", "browser", "video", "game", "other", "unknown")
DEFAULT_TLP_CONF = "/etc/tlp.d/99-power-mode.conf"
SUGGESTION_VERSION = 1
HEARTBEAT_S = 600.0
AUTO_RETRY_S = 120.0     # an auto-cool that did not take is not tried again sooner than this

# app id / window class (lower case) per category. An entry ending in ``*`` is a
# prefix; otherwise it matches the whole id or its last dotted segment
# (``org.gnome.Terminal`` matches ``terminal``). The owner can extend the lists in
# ``observe.json`` (``power_advisor.categories``); anything unlisted is ``other``.
DEFAULT_CATEGORIES: dict[str, tuple[str, ...]] = {
    "terminal": ("foot", "footclient", "alacritty", "kitty", "wezterm", "xterm", "konsole",
                 "terminal", "st", "ghostty", "tilix"),
    "ide": ("code", "code-oss", "vscodium", "cursor", "idea", "pycharm", "clion", "webstorm",
            "goland", "rustrover", "zed", "emacs", "neovide", "sublime_text", "kate", "jetbrains-*"),
    "browser": ("firefox", "chromium", "google-chrome", "brave-browser", "vivaldi-stable",
                "librewolf", "zen", "zen-browser", "epiphany", "qutebrowser"),
    "video": ("mpv", "vlc", "zoom", "us.zoom.xos", "teams-for-linux", "discord", "obs",
              "com.obsproject.studio", "jitsi-meet", "webex", "skype"),
    "game": ("steam", "lutris", "heroic", "gamescope", "steam_app_*"),
}


@dataclass(frozen=True)
class AdvisorSettings:
    """Thresholds and tables. Every value has a hard clamp when read from the file."""

    tick_s: float = 30.0
    hysteresis_s: float = 600.0          # a new suggestion must hold this long
    battery_low_pct: float = 30.0        # no AC and below: saver (with hysteresis)
    battery_critical_pct: float = 15.0   # no AC and below: saver at once
    thermal_c: float = 90.0              # sustained at or above: cool (saver without it) at once
    thermal_window_s: float = 60.0
    thermal_critical_c: float = 98.0     # sustained at or above: warn the owner (and cool at once)
    thermal_critical_window_s: float = 30.0
    notify_every_s: float = 600.0        # at most one critical-heat notification per this
    auto_cool: bool = False              # opt in: apply "cool" by itself while the critical level holds
    cool_below_c: float = 80.0           # cooled down: under this for ...
    cool_below_s: float = 300.0          # ... this long, then suggest going back (never automatic)
    override_cooldown_s: float = 1800.0  # after the owner undoes an auto-cool, no auto-cool for this
    override_c: float = 105.0            # ... unless the package passes this
    warm_c: float = 85.0                 # at or above: never suggest performance
    load_pct: float = 70.0               # smoothed CPU above this ...
    load_window_s: float = 120.0         # ... over this window ...
    performance_categories: tuple[str, ...] = ("ide", "terminal", "game")  # ... on AC with these
    idle_s: float = 600.0                # quiet this long: saver
    idle_cpu_pct: float = 10.0           # "quiet" means smoothed CPU below this
    default_profile: str = "saver"       # normal use: what the first week of data showed the owner picks
    categories: Mapping[str, tuple[str, ...]] = field(default_factory=lambda: dict(DEFAULT_CATEGORIES))


def _num(value: Any, default: float, lo: float, hi: float) -> float:
    try:
        return min(hi, max(lo, float(value)))
    except (TypeError, ValueError):
        return default


def settings_from(raw: Any) -> AdvisorSettings:
    """Settings from the ``power_advisor`` section; anything malformed keeps the default."""
    base = AdvisorSettings()
    if not isinstance(raw, dict):
        return base
    cats = {k: tuple(v) for k, v in DEFAULT_CATEGORIES.items()}
    extra = raw.get("categories")
    if isinstance(extra, dict):
        for name, items in extra.items():
            if name in CATEGORIES and name not in ("other", "unknown") and isinstance(items, list):
                add = tuple(str(i).strip().lower() for i in items if isinstance(i, str) and i.strip())
                cats[name] = tuple(dict.fromkeys(cats.get(name, ()) + add))
    perf = raw.get("performance_categories")
    perf_t = base.performance_categories
    if isinstance(perf, list):
        perf_t = tuple(c for c in perf if c in CATEGORIES and c not in ("other", "unknown"))
    default = raw.get("default_profile")
    return replace(
        base,
        default_profile=default if default in PROFILES else base.default_profile,
        tick_s=_num(raw.get("tick"), base.tick_s, 5.0, 300.0),
        hysteresis_s=_num(raw.get("hysteresis_s"), base.hysteresis_s, 0.0, 7200.0),
        battery_low_pct=_num(raw.get("battery_low_pct"), base.battery_low_pct, 5.0, 80.0),
        battery_critical_pct=_num(raw.get("battery_critical_pct"), base.battery_critical_pct, 1.0, 50.0),
        thermal_c=_num(raw.get("thermal_c"), base.thermal_c, 60.0, 110.0),
        thermal_critical_c=_num(raw.get("thermal_critical_c"), base.thermal_critical_c, 70.0, 110.0),
        thermal_critical_window_s=_num(
            raw.get("thermal_critical_window_s"), base.thermal_critical_window_s, 5.0, 300.0
        ),
        notify_every_s=_num(raw.get("notify_every_s"), base.notify_every_s, 60.0, 86400.0),
        auto_cool=raw.get("auto_cool") is True,
        cool_below_c=_num(raw.get("cool_below_c"), base.cool_below_c, 40.0, 95.0),
        cool_below_s=_num(raw.get("cool_below_s"), base.cool_below_s, 30.0, 3600.0),
        override_cooldown_s=_num(raw.get("override_cooldown_s"), base.override_cooldown_s, 60.0, 86400.0),
        override_c=_num(raw.get("override_c"), base.override_c, 90.0, 130.0),
        warm_c=_num(raw.get("warm_c"), base.warm_c, 50.0, 110.0),
        load_pct=_num(raw.get("load_pct"), base.load_pct, 20.0, 100.0),
        load_window_s=_num(raw.get("load_window_s"), base.load_window_s, 30.0, 900.0),
        idle_s=_num(raw.get("idle_s"), base.idle_s, 60.0, 7200.0),
        performance_categories=perf_t,
        categories=cats,
    )


def categorize(settings: AdvisorSettings, app_id: str = "", klass: str = "") -> str:
    """The category of a focused app (``other`` when unlisted, ``unknown`` with no id)."""
    ids = [s.strip().lower() for s in (app_id, klass) if s and s.strip()]
    if not ids:
        return "unknown"
    for name, entries in settings.categories.items():
        for ident in ids:
            tail = ident.rsplit(".", 1)[-1]
            for entry in entries:
                if entry.endswith("*"):
                    if ident.startswith(entry[:-1]):
                        return name
                elif ident == entry or tail == entry:
                    return name
    return "other"


def _norm_mode(mode: Any) -> str:
    mode = str(mode or "").strip().lower()
    mode = {"ahorro": "saver", "equilibrado": "balanced", "rendimiento": "performance"}.get(mode, mode)
    return mode if mode in MODES else ""


def read_mode(conf: str | Path = DEFAULT_TLP_CONF) -> str:
    """The profile named by the ``# mode:`` line of the TLP drop-in (read only), or ``""``."""
    try:
        text = Path(conf).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""
    m = re.search(r'^#\s*mode:\s*"([a-z-]+)"', text, re.MULTILINE)
    return _norm_mode(m.group(1)) if m else ""


def _ac_state(sample: Mapping[str, Any]) -> Optional[bool]:
    """On mains? ``None`` when the host cannot say (no battery, no supply data)."""
    if isinstance(sample.get("ac"), bool):
        return sample["ac"]
    status = str(sample.get("bat_status") or "").lower()
    if status == "discharging":
        return False
    if status in ("charging", "full", "not charging"):
        return True
    return None


def package_temp(sample: Mapping[str, Any]) -> Optional[float]:
    """The CPU package temperature of a system sample, else the hottest sensor."""
    temps = sample.get("temps")
    if isinstance(temps, dict):
        for key in ("hwmon:coretemp", "zone:x86_pkg_temp"):
            if isinstance(temps.get(key), (int, float)):
                return float(temps[key])
    t = sample.get("temp_max_c")
    return float(t) if isinstance(t, (int, float)) else None


Event = tuple[str, dict[str, Any]]


class PowerAdvisor:
    """The rule engine. Feed it facts with an explicit ``now``; it returns events."""

    def __init__(self, settings: AdvisorSettings = AdvisorSettings()) -> None:
        self.s = settings
        self._cpu: deque[tuple[float, float]] = deque()
        self._temp: deque[tuple[float, float]] = deque()
        self._bat: Optional[float] = None
        self._ac: Optional[bool] = None
        self.category = "unknown"
        self._sway_seen = False
        self._last_activity: Optional[float] = None
        self._quiet_since: Optional[float] = None
        self._started: Optional[float] = None
        self.suggested: Optional[str] = None
        self.since: Optional[float] = None
        self.reasons: list[str] = []
        self._cand: Optional[str] = None
        self._cand_since: Optional[float] = None
        self.current: Optional[str] = None
        self._last_hb: Optional[float] = None
        self._last_notify: Optional[float] = None
        # Auto-cool bookkeeping. ``_pre_cool`` is the profile the owner had before cool, so the
        # advisor can suggest going back. ``_auto_cooled`` marks a cool that the advisor itself
        # applied; ``_expect_auto`` lets the next reading of the mode file be recognised as
        # that switch rather than as the owner's. ``_override_until`` is the owner's veto.
        self._pre_cool = ""
        self._auto_cooled = False
        self._expect_auto = ""
        self._override_until = 0.0
        self._auto_attempt_at: Optional[float] = None
        # Whether the installed ``power-mode`` knows ``cool``. The observer reads it once at
        # start; until then (or when it does not) a thermal emergency falls back to ``saver``.
        self.cool_supported = False

    def set_cool_supported(self, supported: bool) -> None:
        self.cool_supported = bool(supported)

    # ----- inputs -----------------------------------------------------------

    def on_focus(self, now: float, app_id: str = "", klass: str = "") -> None:
        """A window or workspace focus event (``window_focus`` carries the ids)."""
        self._sway_seen = True
        self._last_activity = now
        if app_id or klass:
            self.category = categorize(self.s, app_id, klass)

    def _feed(self, now: float, sample: Mapping[str, Any]) -> None:
        horizon = max(self.s.load_window_s, self.s.thermal_window_s, self.s.thermal_critical_window_s,
                      self.s.cool_below_s) + 2 * self.s.tick_s + 60
        cpu = sample.get("cpu_pct")
        if isinstance(cpu, (int, float)):
            self._cpu.append((now, float(cpu)))
        temp = package_temp(sample)
        if temp is not None:
            self._temp.append((now, temp))
        for dq in (self._cpu, self._temp):
            while dq and now - dq[0][0] > horizon:
                dq.popleft()
        if isinstance(sample.get("bat_pct"), (int, float)):
            self._bat = float(sample["bat_pct"])
        self._ac = _ac_state(sample)

    # ----- derived signals --------------------------------------------------

    def _window(self, dq: "deque[tuple[float, float]]", now: float, span: float) -> list[tuple[float, float]]:
        # Samples arrive about every tick, but never exactly: a tick of 30.02 s would push
        # the sample that opens a 60 s window just outside it, leaving only half the span
        # covered, so a sustained condition could never be confirmed. Half a tick of slack
        # keeps that opening sample in without letting an older one count.
        slack = 0.5 * self.s.tick_s
        return [(t, v) for t, v in dq if now - t <= span + slack]

    def _smoothed_cpu(self, now: float) -> Optional[float]:
        w = self._window(self._cpu, now, self.s.load_window_s)
        return round(sum(v for _, v in w) / len(w), 1) if w else None

    def _covered(self, w: list[tuple[float, float]], now: float, span: float) -> bool:
        """The window holds data for most of its span (not a single fresh sample)."""
        return bool(w) and now - w[0][0] >= 0.75 * span

    def _sustained_at(self, now: float, threshold: float, span: float) -> Optional[float]:
        """The lowest package temperature over ``span`` when it never dipped under ``threshold``."""
        w = self._window(self._temp, now, span)
        if len(w) >= 2 and self._covered(w, now, span) and min(v for _, v in w) >= threshold:
            return min(v for _, v in w)
        return None

    def _temp_sustained(self, now: float) -> Optional[float]:
        return self._sustained_at(now, self.s.thermal_c, self.s.thermal_window_s)

    def _critical_sustained(self, now: float) -> Optional[float]:
        return self._sustained_at(now, self.s.thermal_critical_c, self.s.thermal_critical_window_s)

    def _cooled(self, now: float) -> bool:
        """The package has stayed under ``cool_below_c`` for ``cool_below_s`` (or has no sensor)."""
        w = self._window(self._temp, now, self.s.cool_below_s)
        if not w:
            return True
        covered = now - w[0][0] >= self.s.cool_below_s - 0.5 * self.s.tick_s
        return covered and max(v for _, v in w) < self.s.cool_below_c

    def _idle_for(self, now: float) -> float:
        if self._quiet_since is None:
            return 0.0
        quiet = now - self._quiet_since
        if self._sway_seen and self._last_activity is not None:
            quiet = min(quiet, now - self._last_activity)
        return max(0.0, quiet)

    # ----- the rules --------------------------------------------------------

    def _candidate(self, now: float) -> tuple[str, list[str], bool]:
        s = self.s
        reasons: list[str] = []
        critical = False
        relief = "saver"
        hot = self._temp_sustained(now)
        if hot is not None:
            reasons.append(f"thermal relief: package {hot:.0f}C for {s.thermal_window_s:.0f}s")
            critical = True
            # Heat outranks everything below: the load, the app, AC and idle do not matter.
            relief = COOL if self.cool_supported else "saver"
        crit = self._critical_sustained(now)
        if crit is not None and hot is None:  # the critical level has not yet held for the full 60 s
            reasons.append(f"thermal critical: package {crit:.0f}C for {s.thermal_critical_window_s:.0f}s")
            critical = True
            hot = crit
            relief = COOL if self.cool_supported else "saver"
        on_battery = self._ac is False and self._bat is not None
        if on_battery and self._bat < s.battery_critical_pct:
            reasons.append(f"battery critical {self._bat:.0f}% off AC")
            critical = True
        elif on_battery and self._bat < s.battery_low_pct:
            reasons.append(f"battery {self._bat:.0f}% off AC")
        idle = self._idle_for(now)
        if idle >= s.idle_s:
            reasons.append(f"idle {idle / 60:.0f} min")
        if hot is None and self.current == COOL:
            # The owner (or the advisor) put the machine in cool. Hold the proposal there until the
            # package has been under cool_below_c for a while, then suggest the previous profile.
            # Suggest only: nothing here ever switches back.
            if not self._cooled(now):
                return COOL, [f"holding cool until the package is under {s.cool_below_c:.0f}C"], False
            if not reasons:
                back = self._pre_cool or s.default_profile
                return back, [
                    f"cooled down: package under {s.cool_below_c:.0f}C for {s.cool_below_s / 60:.0f} min, back to {back}"
                ], True  # adopted at once, like the heat that preceded it
        if reasons:
            return (relief if hot is not None else "saver"), reasons, critical
        w = self._window(self._cpu, now, s.load_window_s)
        cpu = self._smoothed_cpu(now)
        latest_t = self._temp[-1][1] if self._temp else None
        warm = latest_t is not None and latest_t >= s.warm_c
        if (
            cpu is not None and cpu > s.load_pct and self._covered(w, now, s.load_window_s)
            and self._ac is not False and not warm
            and self.category in s.performance_categories
        ):
            return "performance", [f"sustained load {cpu:.0f}% for {s.load_window_s / 60:.0f} min on AC in {self.category}"], False
        return s.default_profile, ["normal use"], False

    # ----- the step ---------------------------------------------------------

    def _inputs(self, now: float) -> dict[str, Any]:
        out: dict[str, Any] = {"app_category": self.category, "idle_s": int(self._idle_for(now))}
        cpu = self._smoothed_cpu(now)
        if cpu is not None:
            out["cpu_pct"] = cpu
        if self._temp:
            out["temp_c"] = round(self._temp[-1][1], 1)
        if self._bat is not None:
            out["bat_pct"] = int(self._bat)
        if self._ac is not None:
            out["ac"] = self._ac
        return out

    def step(self, now: float, sample: Optional[Mapping[str, Any]], mode: str) -> list[Event]:
        """One evaluation: new facts (``sample`` may be ``None``), the owner's current profile."""
        events: list[Event] = []
        if self._started is None:
            self._started = now
        if sample:
            self._feed(now, sample)
        cpu = self._smoothed_cpu(now)
        if cpu is not None and cpu < self.s.idle_cpu_pct:
            if self._quiet_since is None:
                self._quiet_since = now
        elif cpu is not None:
            self._quiet_since = None
        # The owner's change is judged against the suggestion they could see.
        events.extend(self._owner(now, _norm_mode(mode)))
        cand, reasons, critical = self._candidate(now)
        if self.suggested is None or critical and cand != self.suggested:
            changed = cand != self.suggested
            self._adopt(now, cand, reasons, events, force=changed)
        elif cand == self.suggested:
            self._cand = self._cand_since = None
            self.reasons = reasons  # same profile, fresher numbers
        else:
            if cand != self._cand:
                self._cand, self._cand_since = cand, now
            if now - (self._cand_since or now) >= self.s.hysteresis_s:
                self._adopt(now, cand, reasons, events, force=True)
        request, auto_state = self._auto_cool_request(now)
        if request is not None:
            events.append(request)
        events.extend(self._thermal_alarm(now, auto_state))
        if self._last_hb is None or now - self._last_hb >= HEARTBEAT_S:
            self._last_hb = now
            if not any(k == "policy_decision" for k, _ in events):
                events.append(("power_heartbeat", {"suggested": self.suggested, "current": self.current or ""}))
        return events

    def _auto_cool_request(self, now: float) -> tuple[Optional[Event], str]:
        """Ask the observer to apply ``cool`` when auto-cool is on and the critical level holds.

        Returns the request (or ``None``) and a short state for the notification: ``off``,
        ``unavailable`` (no ``cool`` in the installed ``power-mode``), ``already_cool``,
        ``paused`` (the owner undid an earlier auto-cool), ``pending`` (tried a moment ago)
        or ``applying``. The owner's veto holds for ``override_cooldown_s`` unless the
        package passes ``override_c``.
        """
        s = self.s
        crit = self._critical_sustained(now)
        if not s.auto_cool or crit is None:
            return None, "off"
        if not self.cool_supported:
            return None, "unavailable"
        if self.current == COOL:
            return None, "already_cool"
        latest = self._temp[-1][1] if self._temp else crit
        if now < self._override_until and latest <= s.override_c:
            return None, "paused"
        if self._auto_attempt_at is not None and now - self._auto_attempt_at < AUTO_RETRY_S:
            return None, "pending"
        self._auto_attempt_at = now
        return ("auto_cool", {"temp_c": round(latest, 1), "previous": self.current or ""}), "applying"

    def note_auto_cool(self, now: float, previous: str) -> None:
        """The observer applied ``cool`` for us: expect it in the mode file, remember what to go back to."""
        self._auto_cooled = True
        self._expect_auto = COOL
        self._auto_attempt_at = now
        self._pre_cool = previous if previous in PROFILES else ""

    def _thermal_alarm(self, now: float, auto: str = "off") -> list[Event]:
        """One ``thermal_critical`` request while the package holds the critical level.

        Rate limited: at most one per ``notify_every_s``. It is a request for the observer to
        warn the owner, not a record; the observer writes the record after it has acted.
        """
        crit = self._critical_sustained(now)
        if crit is None:
            return []
        if self._last_notify is not None and now - self._last_notify < self.s.notify_every_s:
            return []
        self._last_notify = now
        return [(
            "thermal_critical",
            {
                "temp_c": round(self._temp[-1][1], 1) if self._temp else round(crit, 1),
                "sustained_c": round(crit, 1),
                "window_s": self.s.thermal_critical_window_s,
                "current": self.current or "",
                "auto": auto,
            },
        )]

    def _adopt(self, now: float, cand: str, reasons: list[str], events: list[Event], *, force: bool) -> None:
        previous = self.suggested
        self.suggested, self.since, self.reasons = cand, now, reasons
        self._cand = self._cand_since = None
        if force:
            events.append((
                "policy_decision",
                {
                    "type": "power_suggestion",
                    "suggested": cand,
                    "previous": previous,
                    "current": self.current or "",
                    "reasons": list(reasons),
                    "inputs": self._inputs(now),
                },
            ))
            self._last_hb = now

    def _owner(self, now: float, mode: str) -> list[Event]:
        if not mode:
            return []
        if self.current is None:
            self.current = mode  # baseline: the first reading is not a change
            return []
        if mode == self.current:
            return []
        previous, self.current = self.current, mode
        if self._expect_auto == mode:  # the advisor's own auto-cool landed: not the owner's change
            self._expect_auto = ""
            return []
        self._expect_auto = ""
        if mode == COOL:
            self._auto_cooled = False
            if previous in PROFILES:
                self._pre_cool = previous
        else:
            if self._auto_cooled and not self._cooled(now):
                # The owner undid an auto-cool while it was still warm: do not fight them.
                self._override_until = now + self.s.override_cooldown_s
            self._auto_cooled = False
            if previous == COOL:
                self._pre_cool = ""
        return [(
            "owner_power_change",
            {
                "previous": previous,
                "new": mode,
                "suggestion_at_that_time": self.suggested,
                "agreed": self.suggested is not None and mode == self.suggested,
                "seconds_since_suggestion": None if self.since is None else int(now - self.since),
                "reasons": list(self.reasons),
            },
        )]

    def payload(self, now: float) -> Optional[dict[str, Any]]:
        """What the status bar reads (``None`` before the first evaluation)."""
        if self.suggested is None:
            return None
        return {
            "v": SUGGESTION_VERSION,
            "suggested": self.suggested,
            "current": self.current or "",
            "reasons": list(self.reasons)[:3],
            "since": self.since,
            "updated": now,
        }


def suggestion_path(env: Optional[Mapping[str, str]] = None) -> Optional[Path]:
    """``$XDG_RUNTIME_DIR/lhassa/power-suggestion.json``, or ``None`` without a runtime dir."""
    env = os.environ if env is None else env
    base = env.get("XDG_RUNTIME_DIR", "")
    return Path(base) / "lhassa" / "power-suggestion.json" if base else None


def write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    """Write ``payload`` as a ``0600`` file; readers see the old file or the new one."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".power-suggestion.", suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, separators=(",", ":"), sort_keys=True)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _clean(value: Any) -> Any:
    """Never-keep over the nested strings the writer's top-level gate does not see."""
    if isinstance(value, str):
        return WITHHELD if withheld_rule_in_text(value) else value
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    return value


class PowerAdvisorObserver:
    """Runs the advisor inside ``lhassa observe run`` as one more observer."""

    name = "power"

    def __init__(
        self,
        writer: ObserveWriter,
        settings: AdvisorSettings = AdvisorSettings(),
        *,
        proc_root: str | Path = "/proc",
        sys_root: str | Path = "/sys",
        tlp_conf: str | Path = DEFAULT_TLP_CONF,
        out_path: Optional[Path] = None,
        clock: Callable[[], float] = time.time,
        on_state: Callable[[str, str], None] = lambda state, note: None,
        effects: Optional[Effects] = None,
    ) -> None:
        self.writer = writer
        self.effects: Effects = effects if effects is not None else NullEffects()
        self._support_checked = False
        self.settings = settings
        self.advisor = PowerAdvisor(settings)
        self.tlp_conf = Path(tlp_conf)
        self.out_path = out_path
        self._clock = clock
        self._on_state = on_state
        self._sampler = SystemSampler(proc_root, sys_root)
        self._lock = threading.Lock()
        self._shared: Optional[tuple[float, dict]] = None
        self._used_shared = 0.0

    # Listeners the coordinator hands to the other observers (no second reading).
    def on_sample(self, fields: dict[str, Any]) -> None:
        with self._lock:
            self._shared = (self._clock(), dict(fields))

    def on_focus(self, kind: str, fields: dict[str, Any]) -> None:
        with self._lock:
            self.advisor.on_focus(
                self._clock(),
                str(fields.get("app_id") or "") if kind == "window_focus" else "",
                str(fields.get("class") or "") if kind == "window_focus" else "",
            )

    def _emit(self, kind: str, fields: dict[str, Any]) -> None:
        self.writer.emit(kind, _clean(fields))

    def _sample(self, now: float) -> Optional[dict]:
        with self._lock:
            shared = self._shared
        if shared is not None and now - shared[0] <= 2 * self.settings.tick_s:
            if shared[0] > self._used_shared:
                self._used_shared = shared[0]
                return shared[1]
            return None  # already used; the system observer has not sampled again
        return self._sampler.sample() if self._sampler.available() else None

    def tick(self, now: float) -> None:
        if not self._support_checked:  # once: whether power-mode knows "cool"
            self._support_checked = True
            supported = self.effects.cool_supported()
            with self._lock:
                self.advisor.set_cool_supported(supported)
        sample = self._sample(now)
        with self._lock:
            events = self.advisor.step(now, sample, read_mode(self.tlp_conf))
            payload = self.advisor.payload(now)
        alarm: Optional[dict[str, Any]] = None
        request: Optional[dict[str, Any]] = None
        for kind, fields in events:
            if kind == "thermal_critical":
                alarm = fields
            elif kind == "auto_cool":
                request = fields
            else:
                self._emit(kind, fields)
        auto, previous, detail = alarm.get("auto", "off") if alarm else "off", "", ""
        if request is not None:
            auto, previous, detail = self._auto_cool(now, request)
        if alarm is not None or request is not None:
            # A rate-limited alarm still speaks when the advisor has just acted on its own.
            self._warn(alarm or {"temp_c": request.get("temp_c"), "sustained_c": request.get("temp_c"),
                                 "window_s": self.settings.thermal_critical_window_s,
                                 "current": request.get("previous")},
                       auto, previous, detail)
        if payload is not None and self.out_path is not None:
            try:
                write_json_atomic(self.out_path, _clean(payload))
            except OSError:
                pass

    def _auto_cool(self, now: float, request: dict[str, Any]) -> tuple[str, str, str]:
        """Apply ``cool`` (the owner opted in) and record it. Returns ``(state, previous, detail)``."""
        previous = str(request.get("previous") or "")
        try:
            ok, detail = self.effects.apply_cool()
        except Exception as exc:  # the advisor outlives any failure of the switch
            ok, detail = False, type(exc).__name__
        if ok:
            with self._lock:
                self.advisor.note_auto_cool(now, previous)
        self._emit("auto_cool", {
            "type": "power_auto_cool", "temp_c": request.get("temp_c"), "previous": previous,
            "new": "cool", "ok": bool(ok), "result": detail[:120],
        })
        return ("applied" if ok else "failed"), previous, detail

    def _warn(self, fields: dict[str, Any], auto: str = "off", previous: str = "", detail: str = "") -> None:
        """The package holds the critical level: tell the owner what is eating the CPU.

        The toast names the top consumers (names and percentages only). Nothing is stopped.
        The history keeps the numbers and whether the toast was delivered, never the names.
        """
        try:
            consumers = self.effects.top_consumers(3)
            text = critical_message(
                self.effects.language(),
                temp_c=float(fields.get("temp_c") or 0.0),
                window_s=float(fields.get("window_s") or 0.0),
                consumers=consumers,
                current=str(fields.get("current") or ""),
                cool_supported=self.advisor.cool_supported,
                auto=auto, previous=previous, detail=detail,
                cool_below_c=self.settings.cool_below_c, cool_below_s=self.settings.cool_below_s,
            )
            delivered = self.effects.notify(text)
        except Exception:  # a failed toast must never stop the advisor
            consumers, delivered = [], False
        self._emit("thermal_critical", {
            "temp_c": fields.get("temp_c"), "sustained_c": fields.get("sustained_c"),
            "current": fields.get("current"), "consumers": len(consumers), "notified": bool(delivered),
            "auto": auto,
        })

    def run(self, stop: threading.Event) -> None:
        note = "proposes, and cools by itself when the package is critical" if self.settings.auto_cool else "proposes only"
        self._on_state("active", f"every {self.settings.tick_s:g}s, {note}")
        self._emit("power_advisor", {"state": "start", "tick_s": self.settings.tick_s})
        try:
            while not stop.is_set():
                self.tick(self._clock())
                stop.wait(self.settings.tick_s)
        finally:
            self._emit("power_advisor", {"state": "stop"})
            if self.out_path is not None:
                try:
                    self.out_path.unlink()
                except OSError:
                    pass
