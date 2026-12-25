"""Power advisor: rules, hysteresis, owner feedback, JSON, report, privacy, and the no-act guarantee."""

import ast
import json
import os
import re
import subprocess
import threading
from pathlib import Path

import pytest

from lhassa.observe import power_advisor as pa
from lhassa.observe.config import ALL_OBSERVERS, parse_config
from lhassa.observe.coordinator import Coordinator
from lhassa.observe.power_advisor import (
    AdvisorSettings, PowerAdvisor, PowerAdvisorObserver, categorize, read_mode, settings_from, write_json_atomic,
)
from lhassa.observe.power_report import build_report, power_report
from lhassa.observe.writer import ObserveWriter
from lhassa.record import read_log

S = AdvisorSettings()
# The rule tests below pin the rules themselves, so they run with the old balanced default;
# the new shipped default (saver) has its own tests at the end of the file.
B = AdvisorSettings(default_profile="balanced")
T0 = 1_800_000_000.0


def sample(cpu=5.0, temp=50.0, bat=80, ac=True):
    return {"cpu_pct": cpu, "temps": {"hwmon:coretemp": temp}, "temp_max_c": temp, "bat_pct": bat, "ac": ac}


def run(adv, seconds, step=30.0, start=0.0, mode="balanced", **kw):
    """Feed synthetic samples; return (events, last now)."""
    out = []
    t = start
    while t <= start + seconds:
        out += adv.step(T0 + t, sample(**kw), mode)
        t += step
    return out, t - step


def decisions(events):
    return [f for k, f in events if k == "policy_decision"]


# ---- categories -----------------------------------------------------------

def test_categorize():
    assert categorize(S, "foot") == "terminal"
    assert categorize(S, "org.gnome.Terminal") == "terminal"
    assert categorize(S, "", "Code") == "ide"
    assert categorize(S, "steam_app_1234") == "game"
    assert categorize(S, "some-unlisted-app") == "other"
    assert categorize(S) == "unknown"


def test_settings_from_extends_and_clamps():
    s = settings_from({"categories": {"ide": ["MyEditor"], "bogus": ["x"]}, "tick": 1, "idle_s": "x",
                       "performance_categories": ["ide", "other"]})
    assert categorize(s, "myeditor") == "ide" and "bogus" not in s.categories
    assert s.tick_s == 5.0 and s.idle_s == S.idle_s and s.performance_categories == ("ide",)
    assert settings_from("junk") == S


# ---- rules ----------------------------------------------------------------

def test_configured_balanced_default_is_proposed_with_reason():
    adv = PowerAdvisor(B)
    ev = adv.step(T0, sample(), "balanced")
    d = decisions(ev)[0]
    assert d["suggested"] == "balanced" and d["previous"] is None and d["reasons"] == ["normal use"]
    assert d["type"] == "power_suggestion"


def test_battery_low_saver_after_hysteresis_and_reason():
    adv = PowerAdvisor(B)
    adv.step(T0, sample(bat=80, ac=False, cpu=40), "balanced")
    ev, _ = run(adv, 300, start=30, bat=24, ac=False, cpu=40)
    assert not decisions(ev) and adv.suggested == "balanced"  # not yet: 10 min hysteresis
    ev, _ = run(adv, 400, start=330, bat=24, ac=False, cpu=40)
    d = decisions(ev)[0]
    assert d["suggested"] == "saver" and "battery 24% off AC" in d["reasons"]


def test_battery_low_on_ac_is_not_saver():
    adv = PowerAdvisor(B)
    ev, _ = run(adv, 900, bat=10, ac=True, cpu=40)
    assert adv.suggested == "balanced"


def test_battery_critical_is_immediate():
    adv = PowerAdvisor(B)
    adv.step(T0, sample(cpu=40), "balanced")
    ev = adv.step(T0 + 30, sample(bat=12, ac=False, cpu=40), "balanced")
    d = decisions(ev)[0]
    assert d["suggested"] == "saver" and d["reasons"][0].startswith("battery critical 12%")


def test_thermal_relief_sustained_and_immediate():
    adv = PowerAdvisor(B)
    ev, _ = run(adv, 30, temp=92.0, cpu=40)  # 2 samples: not yet covered for 60 s
    assert adv.suggested == "balanced"
    ev, _ = run(adv, 60, start=60, temp=92.0, cpu=40)
    d = decisions(ev)[0]
    assert d["suggested"] == "saver" and d["reasons"][0].startswith("thermal relief: package 92C")


def test_thermal_relief_fires_when_ticks_drift_past_thirty_seconds():
    # Real samples arrive a little late (30.02 s here). The thermal rule must still see a
    # covered 60 s window; before the fix it never fired at this cadence.
    adv = PowerAdvisor(B)
    ev, _ = run(adv, 150, step=30.02, temp=101.0, cpu=60)
    # At 101 C the critical level (30 s) is confirmed one tick before the 60 s relief window,
    # so the decision is made earlier, under the critical reason; the relief reason then takes over.
    assert decisions(ev) and decisions(ev)[-1]["suggested"] == "saver"
    assert adv.suggested == "saver" and adv.reasons[0].startswith("thermal relief: package 101C")


def test_sustained_load_still_confirms_with_drifting_ticks():
    adv = PowerAdvisor(B)
    run(adv, 900, step=30.02, cpu=95.0, temp=60.0)
    assert adv.suggested in {"performance", "balanced"}


def test_single_hot_spike_is_not_thermal():
    adv = PowerAdvisor(B)
    run(adv, 120, temp=60.0, cpu=40)
    adv.step(T0 + 150, sample(temp=97.0, cpu=40), "balanced")
    assert adv.suggested == "balanced"


def test_idle_saver_after_ten_minutes_and_hysteresis():
    adv = PowerAdvisor(B)
    ev, _ = run(adv, 600, cpu=2.0)
    assert adv.suggested == "balanced"  # idle reached only at 10 min, then 10 more of hysteresis
    ev, _ = run(adv, 700, start=630, cpu=2.0)
    d = decisions(ev)[0]
    assert d["suggested"] == "saver" and d["reasons"][0].startswith("idle ")


def test_focus_change_breaks_idle_when_sway_is_seen():
    adv = PowerAdvisor(B)
    adv.on_focus(T0, "firefox")
    run(adv, 1200, cpu=2.0)
    adv.on_focus(T0 + 1190, "foot")
    assert adv._idle_for(T0 + 1200) < 30


def test_sustained_load_in_ide_on_ac_is_performance():
    adv = PowerAdvisor(B)
    adv.on_focus(T0, "code")
    run(adv, 60, cpu=85.0, temp=70.0)
    assert adv.suggested == "balanced"  # window not yet covered, and hysteresis
    ev, _ = run(adv, 900, start=90, cpu=85.0, temp=70.0)
    d = decisions(ev)[0]
    assert d["suggested"] == "performance" and "ide" in d["reasons"][0] and d["inputs"]["app_category"] == "ide"


@pytest.mark.parametrize("kw,app", [
    ({"ac": False}, "code"),            # on battery
    ({"temp": 88.0}, "code"),           # warm
    ({}, "firefox"),                    # wrong category
    ({}, ""),                           # no sway: unknown
    ({"cpu": 60.0}, "code"),            # below threshold
])
def test_performance_needs_all_conditions(kw, app):
    adv = PowerAdvisor(B)
    if app:
        adv.on_focus(T0, app)
    args = {"cpu": 85.0, "temp": 70.0, "ac": True, **kw}
    ev, _ = run(adv, 1500, **args)
    assert adv.suggested != "performance"


def test_hysteresis_holds_then_critical_bypasses():
    adv = PowerAdvisor(B)
    adv.on_focus(T0, "code")
    run(adv, 1500, cpu=85.0, temp=70.0)
    assert adv.suggested == "performance"
    # Load stops: the suggestion must hold for ten minutes before it changes.
    ev, now = run(adv, 400, start=1530, cpu=30.0, temp=70.0)
    assert not decisions(ev) and adv.suggested == "performance"
    ev, now = run(adv, 400, start=1930, cpu=30.0, temp=70.0)
    assert decisions(ev)[0]["suggested"] == "balanced"
    # A thermal emergency does not wait.
    ev, _ = run(adv, 90, start=now + 30, cpu=30.0, temp=95.0)
    assert decisions(ev)[0]["suggested"] == "saver"


def test_flapping_candidate_resets_hysteresis():
    adv = PowerAdvisor(B)
    adv.step(T0, sample(cpu=40), "balanced")
    t = 30
    for i in range(40):  # alternates low/normal battery: never stable for 10 min
        adv.step(T0 + t, sample(bat=25 if i % 6 < 3 else 80, ac=False, cpu=40), "balanced")
        t += 30
    assert adv.suggested == "balanced"


def test_no_ac_info_does_not_block_performance():
    adv = PowerAdvisor(B)
    adv.on_focus(T0, "foot")
    ev, _ = run(adv, 1500, cpu=90.0, temp=70.0, bat=None, ac=None)
    assert adv.suggested == "performance"


# ---- owner feedback -------------------------------------------------------

def test_owner_change_agree_and_disagree():
    adv = PowerAdvisor(B)
    adv.step(T0, sample(), "balanced")  # baseline, suggestion balanced
    ev = adv.step(T0 + 30, sample(), "performance")
    o = [f for k, f in ev if k == "owner_power_change"][0]
    assert o == {"previous": "balanced", "new": "performance", "suggestion_at_that_time": "balanced",
                 "agreed": False, "seconds_since_suggestion": 30, "reasons": ["normal use"]}
    ev = adv.step(T0 + 60, sample(), "balanced")
    o = [f for k, f in ev if k == "owner_power_change"][0]
    assert o["agreed"] is True and o["previous"] == "performance"
    assert not [k for k, _ in adv.step(T0 + 90, sample(), "balanced") if k == "owner_power_change"]


def test_first_reading_is_baseline_and_unknown_modes_ignored():
    adv = PowerAdvisor(B)
    ev = adv.step(T0, sample(), "saver")
    assert not [k for k, _ in ev if k == "owner_power_change"]
    assert not adv.step(T0 + 30, sample(), "")  # unreadable file: no event
    assert not [k for k, _ in adv.step(T0 + 60, sample(), "weird") if k == "owner_power_change"]
    assert adv.current == "saver"


def test_spanish_profile_names_are_normalised(tmp_path):
    conf = tmp_path / "99.conf"
    conf.write_text('# Generated\n# mode: "ahorro"\nX=1\n')
    assert read_mode(conf) == "saver"
    assert read_mode(tmp_path / "missing") == ""


# ---- the observer: sampling, files, JSON ----------------------------------

class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


def make_obs(tmp_path, clock, **kw):
    conf = tmp_path / "99-power-mode.conf"
    conf.write_text('# mode: "balanced"\n')
    out = tmp_path / "run" / "lhassa" / "power-suggestion.json"
    w = ObserveWriter("power", tmp_path / "rec", "i1", clock=clock)
    proc = tmp_path / "proc"
    proc.mkdir(exist_ok=True)
    obs = PowerAdvisorObserver(w, kw.pop("settings", B), proc_root=proc, sys_root=tmp_path / "sys",
                               tlp_conf=conf, out_path=out, clock=clock)
    return obs, w, conf, out


def test_observer_writes_events_and_atomic_json(tmp_path):
    clock = Clock()
    obs, w, conf, out = make_obs(tmp_path, clock)
    obs.on_focus("window_focus", {"app_id": "code", "workspace": "1"})
    obs.on_sample(sample(cpu=20.0, bat=80, ac=False))
    obs.tick(clock.t)
    data = json.loads(out.read_text())
    assert data["v"] == 1 and data["suggested"] == "balanced" and data["current"] == "balanced"
    assert oct(out.stat().st_mode & 0o777) == "0o600"
    assert not [p for p in out.parent.iterdir() if p.name.endswith(".tmp")]
    # The owner changes the profile by hand: recorded, never fought.
    conf.write_text('# mode: "saver"\n')
    clock.t += 30
    obs.on_sample(sample(cpu=20.0, bat=80, ac=False))
    obs.tick(clock.t)
    w.close()
    logs = list((tmp_path / "rec" / "i1" / "observe" / "power").glob("*.jsonl"))
    assert len(logs) == 1 and oct(logs[0].stat().st_mode & 0o777) == "0o600"
    events, torn = read_log(logs[0])
    kinds = [e["t"] for e in events]
    assert not torn and "policy_decision" in kinds and "owner_power_change" in kinds
    change = [e for e in events if e["t"] == "owner_power_change"][0]
    assert change["previous"] == "balanced" and change["new"] == "saver" and change["agreed"] is False
    assert conf.read_text() == '# mode: "saver"\n'  # untouched


def test_observer_prefers_shared_samples_and_does_not_reuse_them(tmp_path):
    clock = Clock()
    obs, w, *_ = make_obs(tmp_path, clock)
    obs.on_sample(sample(cpu=50.0))
    assert obs._sample(clock.t) is not None
    assert obs._sample(clock.t + 1) is None  # same reading, not fed twice
    clock.t += 1000  # stale shared reading: falls back to its own sampler (empty proc: None)
    assert obs._sample(clock.t) is None


def test_json_writer_is_atomic_and_private(tmp_path):
    p = tmp_path / "d" / "x.json"
    write_json_atomic(p, {"a": 1})
    write_json_atomic(p, {"a": 2})
    assert json.loads(p.read_text()) == {"a": 2}
    assert oct(p.stat().st_mode & 0o777) == "0o600" and oct(p.parent.stat().st_mode & 0o777) == "0o700"
    assert [x.name for x in p.parent.iterdir()] == ["x.json"]


def test_stop_removes_json(tmp_path):
    clock = Clock()
    obs, w, conf, out = make_obs(tmp_path, clock)
    stop = threading.Event()
    stop.set()
    obs.tick(clock.t)
    assert out.exists()
    obs.run(stop)
    assert not out.exists()


# ---- privacy --------------------------------------------------------------

def test_titles_and_paths_never_reach_log_or_json(tmp_path):
    clock = Clock()
    obs, w, conf, out = make_obs(tmp_path, clock)
    secret = "/home/owner/.ssh/id_ed25519 passwords.kdbx"
    obs.on_focus("window_focus", {"app_id": "code", "title": secret, "workspace": secret})
    obs.on_focus("window_focus", {"app_id": f"weird-{secret}"})
    obs.on_sample(sample(cpu=20.0))
    obs.tick(clock.t)
    w.close()
    blob = out.read_text() + "".join(p.read_text() for p in (tmp_path / "rec").rglob("*.jsonl"))
    assert "passwords" not in blob and "id_ed25519" not in blob and ".ssh" not in blob and "weird" not in blob
    assert '"app_category":"other"' in blob


def test_nested_strings_pass_never_keep(tmp_path, monkeypatch):
    clock = Clock()
    obs, w, *_ = make_obs(tmp_path, clock)
    monkeypatch.setattr(pa, "withheld_rule_in_text", lambda s: "rule" if "BAD" in s else None)
    obs._emit("policy_decision", {"reasons": ["fine", "BAD thing"], "inputs": {"x": "BAD"}})
    w.close()
    events, _ = read_log(next((tmp_path / "rec").rglob("*.jsonl")))
    assert events[0]["reasons"] == ["fine", "<withheld>"] and events[0]["inputs"]["x"] == "<withheld>"


# ---- never acts -----------------------------------------------------------

def test_modules_cannot_change_the_profile():
    src_dir = Path(pa.__file__).parent
    banned_modules = {"subprocess", "pty", "ctypes"}
    for name in ("power_advisor.py", "power_report.py"):
        tree = ast.parse((src_dir / name).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [node.module or ""]
            else:
                mods = []
            for m in mods:
                assert m.split(".")[0] not in banned_modules, (name, m)
                assert not m.startswith(("lhassa.actionpack", "lhassa.tools", "lhassa.security")), (name, m)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in {"system", "popen", "execv", "execvp", "spawn"}, (name, node.func.attr)
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert "sudo" not in node.value and "power_mode" not in node.value, (name, node.value[:40])
    # The only file it opens is read-only.
    assert not re.search(r"(?<![\w.])open\(", (src_dir / "power_advisor.py").read_text())


def test_full_scenario_runs_no_process_and_leaves_the_profile_alone(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the advisor must not start processes")

    for fn in ("run", "Popen", "call", "check_call", "check_output"):
        monkeypatch.setattr(subprocess, fn, boom)
    monkeypatch.setattr(os, "system", boom)
    clock = Clock()
    obs, w, conf, out = make_obs(tmp_path, clock)
    before = (conf.read_text(), conf.stat().st_mtime_ns)
    obs.on_focus("window_focus", {"app_id": "code"})
    for i in range(80):
        obs.on_sample(sample(cpu=90.0, temp=70.0))
        obs.tick(clock.t)
        clock.t += 30
    assert obs.advisor.suggested == "performance"
    assert (conf.read_text(), conf.stat().st_mtime_ns) == before


# ---- config and coordinator ----------------------------------------------

def test_off_by_default_and_opt_in_by_section():
    assert "power" not in parse_config({"enabled": ["system", "power"]}).enabled
    assert "power" not in parse_config({"power_advisor": {"enabled": False}}).enabled
    cfg = parse_config({"power_advisor": {"enabled": True, "idle_s": 900}})
    assert "power" in cfg.enabled and cfg.power.idle_s == 900
    assert "power" in ALL_OBSERVERS


def test_coordinator_runs_power_alongside_system(tmp_path):
    proc, sysd = tmp_path / "proc", tmp_path / "sys"
    proc.mkdir()
    (proc / "stat").write_text("cpu  100 0 100 800 0 0 0 0 0 0\n")
    (proc / "loadavg").write_text("0.5 0.4 0.3 1/500 1\n")
    conf = tmp_path / "t.conf"
    conf.write_text('# mode: "balanced"\n')
    out = tmp_path / "run" / "s.json"
    cfg = parse_config({"enabled": ["system"], "system": {"interval": 5},
                        "power_advisor": {"enabled": True, "tick": 5}})
    c = Coordinator(cfg, records_dir=tmp_path / "rec", instance_id="i", proc_root=proc, sys_root=sysd,
                    tlp_conf=conf, power_out=out, shell_dir=tmp_path / "sh")
    c.run(duration=1.5)
    snap = c.snapshot(running=False)
    assert snap["observers"]["power"]["events"] >= 2
    assert snap["observers"]["system"]["events"] >= 1
    assert not out.exists()  # removed on stop


# ---- the report -----------------------------------------------------------

def _ev(ts, t, **f):
    return {"ts": ts, "t": t, "seq": int(ts), **f}


def test_report_numbers():
    events = [
        _ev(0, "power_advisor", state="start"),
        _ev(0, "policy_decision", type="power_suggestion", suggested="balanced", current="balanced", reasons=["normal use"]),
        _ev(600, "power_heartbeat", suggested="balanced", current="balanced"),
        _ev(700, "policy_decision", type="power_suggestion", suggested="saver", current="balanced", reasons=["battery 24% off AC"]),
        _ev(760, "owner_power_change", previous="balanced", new="saver", suggestion_at_that_time="saver",
            agreed=True, seconds_since_suggestion=60, reasons=["battery 24% off AC"]),
        _ev(1300, "owner_power_change", previous="saver", new="performance", suggestion_at_that_time="saver",
            agreed=False, seconds_since_suggestion=600, reasons=["battery 24% off AC"]),
        _ev(1400, "owner_power_change", previous="performance", new="balanced", suggestion_at_that_time="saver",
            agreed=False, seconds_since_suggestion=700, reasons=["battery 19% off AC"]),
        _ev(1500, "power_advisor", state="stop"),
        _ev(9000, "power_advisor", state="start"),  # a long gap is not counted
        _ev(9100, "power_heartbeat", suggested="saver", current="saver"),
    ]
    r = build_report(events, days=7)
    assert r["suggestion_changes"] == 2 and r["owner_changes"] == 3 and r["agreed"] == 1
    assert r["agreed_pct"] == 33.3 and r["agreed_within_window"] == 1
    assert r["matrix"] == {"saver": {"balanced": 1, "performance": 1, "saver": 1}}
    assert r["disagreement_reasons"] == [{"reason": "battery N% off AC", "n": 2}]
    assert r["time_under_suggestion_s"]["balanced"] == 700 and r["time_under_suggestion_s"]["saver"] == 800
    assert r["time_under_owner_profile_s"]["saver"] == 540
    assert 0 < r["time_agreement_pct"] < 100


def test_report_reads_logs_and_filters_days(tmp_path):
    clock = Clock()
    obs, w, conf, out = make_obs(tmp_path, clock)
    obs.on_sample(sample())
    obs.tick(clock.t)
    conf.write_text('# mode: "saver"\n')
    clock.t += 30
    obs.tick(clock.t)
    w.close()
    r = power_report(tmp_path / "rec", "i1", days=7, now=clock.t + 60)
    assert r["owner_changes"] == 1 and r["agreed"] == 0
    assert power_report(tmp_path / "rec", "i1", days=1, now=clock.t + 5 * 86400)["events"] == 0
    assert power_report(tmp_path / "none", "x")["agreed_pct"] is None


def test_report_cli(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from lhassa.observe.surfaces.cli import observe_app

    class Cfg:
        records_dir, instance_id = tmp_path / "rec", "i1"

    monkeypatch.setattr("lhassa.observe.surfaces.cli._config", lambda: Cfg)
    res = CliRunner().invoke(observe_app, ["power", "report", "--json"])
    assert res.exit_code == 0 and json.loads(res.stdout)["events"] == 0
    res = CliRunner().invoke(observe_app, ["power", "report"])
    assert res.exit_code == 0 and "No power advisor events" in res.stdout


# ---- the shipped default: saver for normal use -----------------------------

def test_shipped_default_is_saver_for_normal_use():
    adv = PowerAdvisor()
    ev = adv.step(T0, sample(), "saver")
    d = decisions(ev)[0]
    assert S.default_profile == "saver"
    assert d["suggested"] == "saver" and d["reasons"] == ["normal use"]


def test_performance_still_wins_under_sustained_load_on_ac():
    adv = PowerAdvisor()
    adv.category = "ide"
    run(adv, 900, mode="saver", cpu=95)
    assert adv.suggested == "performance"


def test_default_profile_setting_is_validated():
    assert settings_from({"default_profile": "balanced"}).default_profile == "balanced"
    assert settings_from({"default_profile": "turbo"}).default_profile == "saver"
    assert settings_from({}).default_profile == "saver"
