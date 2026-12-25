"""Thermal protection in the power advisor: ``cool`` proposals, critical level, auto-cool."""

import subprocess
from types import SimpleNamespace

import pytest

from lhassa.observe.power_advisor import (
    AdvisorSettings, PowerAdvisor, PowerAdvisorObserver, read_mode,
)
from lhassa.observe.power_effects import NullEffects, SystemEffects, detect_cool_support
from lhassa.observe.writer import ObserveWriter

T0 = 1_800_000_000.0
S = AdvisorSettings()


def sample(cpu=5.0, temp=50.0, bat=80, ac=True):
    return {"cpu_pct": cpu, "temps": {"hwmon:coretemp": temp}, "temp_max_c": temp, "bat_pct": bat, "ac": ac}


def run(adv, seconds, step=30.0, start=0.0, mode="saver", temp=50.0, **kw):
    """Feed constant synthetic samples; return (events, last now)."""
    out, t = [], start
    while t <= start + seconds:
        out += adv.step(T0 + t, sample(temp=temp, **kw), mode)
        t += step
    return out, t - step


def decisions(events):
    return [f for k, f in events if k == "policy_decision"]


def cool_advisor(settings=S):
    adv = PowerAdvisor(settings)
    adv.set_cool_supported(True)
    return adv


# ---- a thermal emergency proposes cool, or saver when cool is unsupported ---------------

def test_thermal_emergency_proposes_cool_when_supported():
    adv = cool_advisor()
    ev, _ = run(adv, 90, temp=92.0, cpu=40)
    d = decisions(ev)[-1]
    assert d["suggested"] == "cool" and d["reasons"][0].startswith("thermal relief: package 92C")
    assert adv.suggested == "cool"


def test_thermal_emergency_falls_back_to_saver_without_cool():
    adv = PowerAdvisor(S)  # cool_supported defaults to False
    run(adv, 90, temp=92.0, cpu=40)
    assert adv.suggested == "saver"


@pytest.mark.parametrize("kw,app", [
    ({"ac": True, "cpu": 95.0}, "code"),      # heavy load on AC in an IDE: would be performance
    ({"ac": True, "cpu": 2.0}, ""),           # idle
    ({"ac": False, "cpu": 40.0, "bat": 90}, "firefox"),
    ({"ac": True, "cpu": 60.0}, "steam"),     # a game
])
def test_thermal_emergency_outranks_usage_category_ac_and_idle(kw, app):
    adv = cool_advisor()
    if app:
        adv.on_focus(T0, app)
    run(adv, 120, temp=95.0, **kw)
    assert adv.suggested == "cool"


def test_cool_fires_with_drifting_ticks():
    adv = cool_advisor()
    ev, _ = run(adv, 150, step=30.02, temp=101.0, cpu=60)
    assert decisions(ev)[-1]["suggested"] == "cool" and adv.suggested == "cool"


def test_cool_is_adopted_without_waiting_for_hysteresis():
    adv = cool_advisor()
    run(adv, 600, temp=60.0, cpu=40)
    assert adv.suggested == "saver"
    ev, _ = run(adv, 60, start=630, temp=93.0, cpu=40)
    assert decisions(ev) and adv.suggested == "cool"


def test_a_single_hot_spike_is_not_a_thermal_emergency():
    adv = cool_advisor()
    run(adv, 120, temp=60.0)
    adv.step(T0 + 150, sample(temp=99.0), "saver")
    assert adv.suggested == "saver"


# ---- support detection ------------------------------------------------------------------

def fake_run(stdout="", returncode=0, raises=None):
    def _run(argv, **kw):
        if raises:
            raise raises
        return SimpleNamespace(stdout=stdout, stderr="", returncode=returncode)
    return _run


NEW_HELP = "Usage:\n  power-mode [saver|balanced|performance|cool]\n  power-mode current\n"
OLD_HELP = "Usage:\n  power-mode [saver|balanced|performance]\n  power-mode current\n"


def test_detect_cool_support():
    def which(name):
        return "/usr/local/bin/power-mode"

    assert detect_cool_support(fake_run(NEW_HELP), which) is True
    assert detect_cool_support(fake_run(OLD_HELP), which) is False
    assert detect_cool_support(fake_run(NEW_HELP, returncode=1), which) is False
    assert detect_cool_support(fake_run(raises=OSError("boom")), which) is False
    assert detect_cool_support(fake_run(raises=subprocess.TimeoutExpired("x", 5)), which) is False
    assert detect_cool_support(fake_run(NEW_HELP), lambda name: None) is False


def test_support_is_asked_once_and_cached():
    calls = []

    def _run(argv, **kw):
        calls.append(argv)
        return SimpleNamespace(stdout=NEW_HELP, stderr="", returncode=0)

    fx = SystemEffects(run=_run, which=lambda n: "/x/power-mode")
    assert fx.cool_supported() and fx.cool_supported() and fx.cool_supported()
    assert calls == [["/x/power-mode", "--help"]]


# ---- observer wiring --------------------------------------------------------------------

class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


class FakeEffects(NullEffects):
    def __init__(self, supported=True):
        self.supported, self.asked = supported, 0

    def cool_supported(self):
        self.asked += 1
        return self.supported


def make_obs(tmp_path, clock, effects=None, settings=S, mode="saver"):
    conf = tmp_path / "99-power-mode.conf"
    conf.write_text(f'# mode: "{mode}"\n')
    out = tmp_path / "run" / "lhassa" / "power-suggestion.json"
    w = ObserveWriter("power", tmp_path / "rec", "i1", clock=clock)
    proc = tmp_path / "proc"
    proc.mkdir(exist_ok=True)
    obs = PowerAdvisorObserver(w, settings, proc_root=proc, sys_root=tmp_path / "sys", tlp_conf=conf,
                               out_path=out, clock=clock, effects=effects)
    return obs, conf, out


def drive(obs, clock, seconds, step=30.02, **kw):
    end = clock.t + seconds
    while clock.t <= end:
        obs.on_sample(sample(**kw))
        obs.tick(clock.t)
        clock.t += step


def test_observer_proposes_cool_when_power_mode_supports_it(tmp_path):
    clock = Clock()
    fx = FakeEffects(True)
    obs, conf, out = make_obs(tmp_path, clock, fx)
    drive(obs, clock, 150, temp=96.0, cpu=70)
    assert obs.advisor.suggested == "cool" and fx.asked == 1  # read once, then cached


def test_observer_falls_back_to_saver_when_cool_is_unsupported(tmp_path):
    clock = Clock()
    obs, conf, out = make_obs(tmp_path, clock, FakeEffects(False))
    drive(obs, clock, 150, temp=96.0, cpu=70)
    assert obs.advisor.suggested == "saver"


def test_cool_is_a_known_mode_in_the_drop_in(tmp_path):
    conf = tmp_path / "c.conf"
    conf.write_text('# Generated\n# mode: "cool"\n')
    assert read_mode(conf) == "cool"
