"""Thermal protection in the power advisor: ``cool`` proposals, critical level, auto-cool."""

import subprocess
from types import SimpleNamespace

import pytest

from lhassa.observe.power_advisor import (
    AdvisorSettings, PowerAdvisor, PowerAdvisorObserver, read_mode, settings_from,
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


# ---- the critical level: 98 C for 30 s --------------------------------------------------

def alarms(events):
    return [f for k, f in events if k == "thermal_critical"]


def test_critical_level_defaults_and_clamps():
    assert S.thermal_critical_c == 98.0 and S.thermal_critical_window_s == 30.0 and S.notify_every_s == 600.0
    s = settings_from({"thermal_critical_c": 500, "thermal_critical_window_s": 1, "notify_every_s": 0})
    assert (s.thermal_critical_c, s.thermal_critical_window_s, s.notify_every_s) == (110.0, 5.0, 60.0)
    assert settings_from({"thermal_critical_c": "x"}).thermal_critical_c == 98.0


def test_critical_is_detected_after_thirty_seconds_with_drifting_ticks():
    adv = cool_advisor()
    ev, t = run(adv, 0, step=30.02, temp=99.0)
    assert not alarms(ev)  # one sample is not sustained
    ev = adv.step(T0 + 30.02, sample(temp=99.0), "saver")
    assert len(alarms(ev)) == 1
    a = alarms(ev)[0]
    assert a["temp_c"] == 99.0 and a["window_s"] == 30.0 and a["current"] == "saver"
    # Already a cool proposal at 30 s: the critical level does not wait for the 60 s window.
    assert adv.suggested == "cool" and adv.reasons[0].startswith("thermal critical: package 99C")


def test_below_critical_there_is_no_alarm_but_the_relief_proposal_stands():
    adv = cool_advisor()
    ev, _ = run(adv, 300, step=30.02, temp=94.0)
    assert not alarms(ev) and adv.suggested == "cool"


def test_a_dip_below_critical_breaks_the_sustain():
    adv = cool_advisor()
    adv.step(T0, sample(temp=99.0), "saver")
    assert not alarms(adv.step(T0 + 30.02, sample(temp=97.0), "saver"))
    assert not alarms(adv.step(T0 + 60.04, sample(temp=99.0), "saver"))
    assert alarms(adv.step(T0 + 90.06, sample(temp=99.0), "saver"))


def test_critical_notification_is_rate_limited():
    adv = cool_advisor()
    ev, last = run(adv, 590, step=30.0, temp=100.0)
    assert len(alarms(ev)) == 1  # 20 ticks of heat, one request
    ev, _ = run(adv, 120, step=30.0, start=last + 30, temp=100.0)
    assert len(alarms(ev)) == 1  # the 10 minute mark has passed: one more, then quiet again
    ev, _ = run(adv, 400, step=30.0, start=last + 180, temp=100.0)
    assert not alarms(ev)


def test_critical_alarm_without_cool_support_still_warns_and_proposes_saver():
    adv = PowerAdvisor(S)
    ev, _ = run(adv, 60, step=30.02, temp=100.0)
    assert alarms(ev) and adv.suggested == "saver"


# ---- the observer: the toast, its words, its privacy ------------------------------------

class RecordingEffects(NullEffects):
    def __init__(self, supported=True, lang="en", consumers=None, delivers=True):
        self.supported, self.lang, self.delivers = supported, lang, delivers
        self.consumers = consumers if consumers is not None else [("firefox", 182.4), ("cc1plus", 95.0), ("node", 60.2)]
        self.toasts = []
        self.consumer_calls = 0

    def cool_supported(self):
        return self.supported

    def top_consumers(self, n=3):
        self.consumer_calls += 1
        return self.consumers[:n]

    def notify(self, text):
        self.toasts.append(text)
        return self.delivers

    def language(self):
        return self.lang


def records(tmp_path, kind):
    from lhassa.record import read_log

    out = []
    for f in (tmp_path / "rec").rglob("*.jsonl"):
        out += [e for e in read_log(f)[0] if e.get("t") == kind]
    return out


def test_critical_sends_one_toast_naming_the_top_three(tmp_path):
    clock, fx = Clock(), RecordingEffects()
    obs, conf, out = make_obs(tmp_path, clock, fx, mode="performance")
    drive(obs, clock, 590, temp=100.0, cpu=90)
    assert len(fx.toasts) == 1 and fx.consumer_calls == 1
    text = fx.toasts[0]
    assert "firefox 182%" in text and "cc1plus 95%" in text and "node 60%" in text
    assert text.startswith("The CPU is at 100 C:") and "I have not stopped anything" in text
    assert "cool mode" in text and "\u2014" not in text
    obs.writer.close()
    rec = records(tmp_path, "thermal_critical")
    assert len(rec) == 1 and rec[0]["notified"] is True and rec[0]["consumers"] == 3
    assert "firefox" not in str(rec)  # names stay on the toast, not in the history


def test_toast_is_in_spanish_when_the_language_is_spanish(tmp_path):
    clock, fx = Clock(), RecordingEffects(lang="es")
    obs, conf, out = make_obs(tmp_path, clock, fx)
    drive(obs, clock, 100, temp=99.0)
    assert len(fx.toasts) == 1
    assert fx.toasts[0].startswith("El procesador está a 99 C:") and "No he detenido nada" in fx.toasts[0]
    assert "modo cool" in fx.toasts[0] and "\u2014" not in fx.toasts[0]


def test_toast_says_saver_when_cool_is_not_installed(tmp_path):
    clock, fx = Clock(), RecordingEffects(supported=False)
    obs, conf, out = make_obs(tmp_path, clock, fx)
    drive(obs, clock, 100, temp=99.0)
    assert "saver" in fx.toasts[0] and "no cool mode" in fx.toasts[0]


def test_toast_when_already_cool_and_no_consumers_readable(tmp_path):
    clock, fx = Clock(), RecordingEffects(consumers=[])
    obs, conf, out = make_obs(tmp_path, clock, fx, mode="cool")
    drive(obs, clock, 100, temp=99.0)
    assert "already in cool mode" in fx.toasts[0] and "busiest" not in fx.toasts[0]


def test_toast_is_rate_limited_in_the_observer(tmp_path):
    clock, fx = Clock(), RecordingEffects()
    obs, conf, out = make_obs(tmp_path, clock, fx)
    drive(obs, clock, 1700, temp=101.0)  # 28 minutes of heat
    assert len(fx.toasts) == 3  # at 30 s, at 10 min, at 20 min


def test_a_failing_toast_never_breaks_the_advisor(tmp_path):
    class Boom(RecordingEffects):
        def notify(self, text):
            raise RuntimeError("no bus")

    clock = Clock()
    obs, conf, out = make_obs(tmp_path, clock, Boom())
    drive(obs, clock, 100, temp=101.0)
    assert obs.advisor.suggested == "cool"
    obs.writer.close()
    assert records(tmp_path, "thermal_critical")[0]["notified"] is False


# ---- top consumers from /proc ----------------------------------------------------------

def write_stat(root, pid, name, utime, stime):
    d = root / str(pid)
    d.mkdir(parents=True, exist_ok=True)
    rest = ["S", "1", "1", "1", "0", "-1", "0", "0", "0", "0", "0", str(utime), str(stime)] + ["0"] * 30
    (d / "stat").write_text(f"{pid} ({name}) " + " ".join(rest) + "\\n")


def test_top_cpu_consumers_aggregates_by_name_and_reads_only_names(tmp_path):
    from lhassa.observe.power_effects import top_cpu_consumers

    write_stat(tmp_path, 10, "firefox", 100, 0)
    write_stat(tmp_path, 11, "firefox", 100, 0)
    write_stat(tmp_path, 20, "cc1plus", 0, 0)
    write_stat(tmp_path, 30, "idle thing", 5, 5)
    write_stat(tmp_path, 40, "Web Content", 0, 0)  # a name with a space
    (tmp_path / "self").mkdir()
    (tmp_path / "meminfo").write_text("x")
    ticks = iter([0.0, 2.0])  # two seconds pass between the reads

    def sleep(_):
        write_stat(tmp_path, 10, "firefox", 100 + 100, 0)      # +100 ticks
        write_stat(tmp_path, 11, "firefox", 100, 60)           # +60 ticks
        write_stat(tmp_path, 20, "cc1plus", 150, 0)            # +150 ticks
        write_stat(tmp_path, 40, "Web Content", 20, 0)         # +20 ticks
        write_stat(tmp_path, 50, "newborn", 900, 0)            # not present at the first read

    got = top_cpu_consumers(3, proc_root=tmp_path, sleep=sleep, clock=lambda: next(ticks), clk_tck=100)
    assert got == [("firefox", 80.0), ("cc1plus", 75.0), ("Web Content", 10.0)]


def test_top_cpu_consumers_survives_a_missing_proc(tmp_path):
    from lhassa.observe.power_effects import top_cpu_consumers

    assert top_cpu_consumers(3, proc_root=tmp_path / "nope", sleep=lambda s: None, clk_tck=100) == []


# ---- opt-in auto-cool -------------------------------------------------------------------

AUTO = AdvisorSettings(auto_cool=True)


def autos(events):
    return [f for k, f in events if k == "auto_cool"]


class Rig:
    """Drives a bare advisor like the observer does: it applies auto-cool requests itself."""

    def __init__(self, settings=AUTO, mode="performance"):
        self.adv = cool_advisor(settings)
        self.mode, self.t = mode, 0.0
        self.applied = []     # (time, previous mode)
        self.alarms = []      # (time, auto state)

    def tick(self, temp, seconds=30.02, mode=None):
        """One tick of ``temp`` after ``seconds``; ``mode`` is what the owner's mode file reads now."""
        self.t += seconds
        if mode is not None:
            self.mode = mode
        ev = self.adv.step(T0 + self.t, sample(temp=temp), self.mode)
        for f in autos(ev):
            self.applied.append((self.t, f["previous"]))
            self.adv.note_auto_cool(T0 + self.t, f["previous"])
            self.mode = "cool"  # power-mode wrote the drop-in
        for f in alarms(ev):
            self.alarms.append((self.t, f["auto"]))
        return ev

    def hold(self, temp, seconds, step=30.02):
        n = int(seconds // step)
        for _ in range(n):
            self.tick(temp, step)


def test_auto_cool_is_off_by_default():
    assert S.auto_cool is False
    assert settings_from({"auto_cool": "yes"}).auto_cool is False  # only a real true turns it on
    assert settings_from({"auto_cool": True}).auto_cool is True
    r = Rig(AdvisorSettings())
    r.hold(101.0, 120)
    assert not r.applied and r.alarms  # warns, never acts


def test_auto_cool_applies_when_the_critical_level_holds():
    r = Rig()
    r.tick(99.0)
    assert not r.applied  # one sample is not sustained
    r.tick(99.0)
    assert r.applied == [(pytest.approx(60.04), "performance")]
    assert r.alarms == [(pytest.approx(60.04), "applying")]
    r.hold(99.0, 300)
    assert len(r.applied) == 1 and r.mode == "cool"  # already cool: nothing more to apply


def test_auto_cool_needs_cool_support_and_a_sustained_level():
    r = Rig()
    r.adv.set_cool_supported(False)
    r.hold(101.0, 120)
    assert not r.applied and r.alarms[0][1] == "unavailable"
    r = Rig()
    r.hold(94.0, 300)  # hot, but under the critical level: proposal only
    assert not r.applied


def test_a_failed_auto_cool_is_retried_after_the_retry_gap_only():
    r = Rig()
    calls = []
    r.adv.note_auto_cool = lambda now, prev: None  # the switch did not take: nothing is expected
    for _ in range(3):
        ev = r.tick(100.0)
        calls += autos(ev)
        r.mode = "performance"  # the drop-in never changed
    assert len(calls) == 1
    for _ in range(4):
        calls += autos(r.tick(100.0))
        r.mode = "performance"
    assert len(calls) == 2  # a second try only after 120 s


def test_owner_override_blocks_auto_cool_for_thirty_minutes():
    r = Rig()
    r.hold(100.0, 90)
    assert len(r.applied) == 1
    r.tick(97.0)  # the drop-in reads cool
    # The owner undoes it by hand while it is still hot.
    r.tick(97.0, mode="performance")
    assert r.adv.current == "performance"
    r.hold(100.0, 600)
    assert len(r.applied) == 1  # paused
    assert r.alarms[-1][1] in {"paused", "off"} and any(a == "paused" for _, a in r.alarms)
    r.hold(100.0, 1100)
    assert len(r.applied) == 1  # still inside the 30 minutes
    r.hold(100.0, 300)
    assert len(r.applied) == 2  # the veto has expired


def test_owner_override_is_lifted_by_extreme_heat():
    r = Rig()
    r.hold(100.0, 90)
    r.tick(97.0)
    r.tick(97.0, mode="performance")
    r.hold(100.0, 300)
    assert len(r.applied) == 1
    r.hold(106.0, 90)  # passes 105 C
    assert len(r.applied) == 2


def test_the_owner_choosing_cool_by_hand_is_not_an_auto_cool():
    r = Rig()
    r.tick(60.0, mode="performance")
    r.tick(60.0, mode="cool")
    assert not r.applied and r.adv._auto_cooled is False and r.adv._pre_cool == "performance"


def test_advisors_own_cool_is_not_reported_as_an_owner_change():
    r = Rig()
    ev = []
    for _ in range(6):
        ev += r.tick(100.0)
    assert r.applied and not [e for e in ev if e[0] == "owner_power_change"]


def test_after_cooling_it_suggests_the_previous_mode_but_never_switches():
    r = Rig()
    r.hold(100.0, 90)
    assert r.applied and r.mode == "cool" and r.adv.suggested == "cool"
    r.hold(70.0, 200)
    assert r.adv.suggested == "cool"  # not yet 5 minutes under 80 C
    r.hold(70.0, 200)
    assert r.adv.suggested == "performance"
    assert "cooled down" in r.adv.reasons[0] and "performance" in r.adv.reasons[0]
    assert r.mode == "cool" and len(r.applied) == 1  # suggest only: the mode stays cool


def test_a_warm_package_keeps_the_cool_proposal():
    r = Rig()
    r.hold(100.0, 90)
    r.hold(85.0, 900)  # cooler, but not under 80
    assert r.adv.suggested == "cool"


def test_a_hot_spike_while_cooling_resets_the_cooled_clock():
    r = Rig()
    r.hold(100.0, 90)
    r.hold(70.0, 250)
    r.tick(82.0)
    r.hold(70.0, 100)
    assert r.adv.suggested == "cool"


def test_following_the_return_suggestion_does_not_arm_the_veto():
    r = Rig()
    r.hold(100.0, 90)
    r.hold(70.0, 400)
    assert r.adv.suggested == "performance"
    r.tick(70.0, mode="performance")  # the owner agrees and goes back
    assert r.adv._override_until == 0.0
    r.hold(100.0, 90)
    assert len(r.applied) == 2  # heat again: cooled again at once


def test_a_manual_cool_also_gets_a_return_suggestion():
    r = Rig(AdvisorSettings(), mode="balanced")
    r.hold(60.0, 60)
    r.tick(60.0, mode="cool")
    r.hold(60.0, 400)
    assert r.adv.suggested == "balanced"


def test_cool_with_unknown_previous_returns_to_the_default_profile():
    r = Rig(AdvisorSettings(), mode="cool")
    r.hold(60.0, 400)
    assert r.adv.suggested == r.adv.s.default_profile


# ---- auto-cool through the observer: fake runner, history, toast -----------------------

class ActingEffects(RecordingEffects):
    def __init__(self, conf, ok=True, **kw):
        super().__init__(**kw)
        self.conf, self.ok, self.applied = conf, ok, 0

    def apply_cool(self):
        self.applied += 1
        if self.ok:
            self.conf.write_text('# mode: "cool"\n')
            return True, "power_mode cool: Mode applied: cool"
        return False, "power_mode cool: failed; sudo: a password is required"


def acting_obs(tmp_path, clock, mode="performance", ok=True, auto=True, lang="en"):
    conf = tmp_path / "99-power-mode.conf"
    fx = ActingEffects(conf, ok=ok, lang=lang)
    obs, conf2, out = make_obs(tmp_path, clock, fx, settings=AdvisorSettings(auto_cool=auto), mode=mode)
    assert conf2 == conf
    return obs, fx, conf


def test_observer_applies_cool_records_it_and_says_so(tmp_path):
    clock = Clock()
    obs, fx, conf = acting_obs(tmp_path, clock)
    drive(obs, clock, 100, temp=100.0, cpu=90)
    assert fx.applied == 1
    assert len(fx.toasts) == 1  # one toast, not one for the alarm and one for the action
    assert "I switched the power mode to cool (it was performance)" in fx.toasts[0]
    assert "I have not stopped anything" in fx.toasts[0] and "firefox 182%" in fx.toasts[0]
    drive(obs, clock, 200, temp=100.0, cpu=90)
    assert fx.applied == 1 and conf.read_text() == '# mode: "cool"\n'
    obs.writer.close()
    auto = records(tmp_path, "auto_cool")
    assert len(auto) == 1 and auto[0]["ok"] is True and auto[0]["previous"] == "performance" and auto[0]["new"] == "cool"
    assert not records(tmp_path, "owner_power_change")
    assert records(tmp_path, "thermal_critical")[0]["auto"] == "applied"


def test_observer_toast_in_spanish_when_it_cools(tmp_path):
    clock = Clock()
    obs, fx, conf = acting_obs(tmp_path, clock, lang="es")
    drive(obs, clock, 100, temp=100.0)
    assert "Cambié el modo de energía a cool (estabas en performance)" in fx.toasts[0]
    assert "\u2014" not in fx.toasts[0]


def test_observer_reports_a_failed_switch_and_keeps_the_proposal(tmp_path):
    clock = Clock()
    obs, fx, conf = acting_obs(tmp_path, clock, ok=False)
    drive(obs, clock, 100, temp=100.0)
    assert fx.applied == 1 and "could not" in fx.toasts[0]
    assert obs.advisor.suggested == "cool" and conf.read_text() == '# mode: "performance"\n'
    obs.writer.close()
    assert records(tmp_path, "auto_cool")[0]["ok"] is False


def test_observer_without_the_opt_in_never_applies(tmp_path):
    clock = Clock()
    obs, fx, conf = acting_obs(tmp_path, clock, auto=False)
    drive(obs, clock, 700, temp=101.0)
    assert fx.applied == 0 and fx.toasts and "I suggest cool mode" in fx.toasts[0]


def test_observer_does_not_fight_an_owner_who_undoes_the_cool(tmp_path):
    clock = Clock()
    obs, fx, conf = acting_obs(tmp_path, clock)
    drive(obs, clock, 100, temp=100.0)
    assert fx.applied == 1
    conf.write_text('# mode: "performance"\n')  # the owner switches back by hand
    drive(obs, clock, 900, temp=100.0)
    assert fx.applied == 1  # inside the 30 minutes
    assert any("paused" in t for t in fx.toasts)
    drive(obs, clock, 1200, temp=100.0)
    assert fx.applied == 2
    obs.writer.close()
    changes = records(tmp_path, "owner_power_change")
    assert changes and changes[0]["new"] == "performance" and changes[0]["agreed"] is False


def test_the_status_note_says_when_auto_cool_is_on(tmp_path):
    import threading

    notes = []
    clock = Clock()
    conf = tmp_path / "c.conf"
    conf.write_text('# mode: "saver"\n')
    w = ObserveWriter("power", tmp_path / "rec", "i1", clock=clock)
    stop = threading.Event()
    stop.set()
    for auto in (False, True):
        obs = PowerAdvisorObserver(w, AdvisorSettings(auto_cool=auto), tlp_conf=conf, clock=clock,
                                   on_state=lambda st, note: notes.append(note))
        obs.run(stop)
    assert notes[0].endswith("proposes only") and "cools by itself" in notes[1]


# ---- the apply path: lhassa action run, never sudo --------------------------------------

def test_apply_cool_goes_through_the_governed_action_in_a_transient_unit(tmp_path, monkeypatch):
    from lhassa.observe import power_effects as pe

    exe = tmp_path / "lhassa"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    monkeypatch.setattr(pe, "lhassa_command", lambda which=None: str(exe))
    seen = {}

    def _run(argv, **kw):
        seen["argv"], seen["kw"] = argv, kw
        return SimpleNamespace(stdout="power_mode cool: Mode applied: cool\n", stderr="", returncode=0)

    ok, text = pe.apply_cool_via_action(
        _run, lambda n: "/usr/bin/systemd-run" if n == "systemd-run" else None,
        environ={"LHASSA_INSTANCE_ID": "i", "PATH": "/x", "HOME": "/h"}, cwd="/work",
    )
    argv = seen["argv"]
    assert ok and "Mode applied: cool" in text
    assert argv[:2] == ["/usr/bin/systemd-run", "--user"] and "--wait" in argv and "--pipe" in argv
    assert "--working-directory=/work" in argv and "--setenv=LHASSA_INSTANCE_ID" in argv
    assert "--setenv=PATH" not in argv and "--setenv=HOME" not in argv
    assert argv[argv.index("--") + 1:] == [str(exe), "action", "run", "power_mode", "--param", "mode=cool"]
    assert not any("sudo" in a for a in argv) and seen["kw"]["timeout"] > 0


def test_apply_cool_without_systemd_run_calls_the_action_directly(monkeypatch):
    from lhassa.observe import power_effects as pe

    monkeypatch.setattr(pe, "lhassa_command", lambda which=None: "/v/bin/lhassa")
    seen = {}

    def _run(argv, **kw):
        seen["argv"] = argv
        return SimpleNamespace(stdout="", stderr="power_mode cool: failed; nope\nUsage:\n  power-mode [x]\n", returncode=1)

    ok, text = pe.apply_cool_via_action(_run, lambda n: None, environ={})
    assert seen["argv"] == ["/v/bin/lhassa", "action", "run", "power_mode", "--param", "mode=cool"]
    assert ok is False and text == "power_mode cool: failed; nope Usage:"  # the first lines, not the usage dump


def test_apply_cool_degrades_on_timeout_and_missing_binary(monkeypatch):
    from lhassa.observe import power_effects as pe

    monkeypatch.setattr(pe, "lhassa_command", lambda which=None: "/v/bin/lhassa")
    ok, text = pe.apply_cool_via_action(fake_run(raises=subprocess.TimeoutExpired("x", 30)), lambda n: None, environ={})
    assert (ok, text) == (False, "timed out")
    monkeypatch.setattr(pe, "lhassa_command", lambda which=None: None)
    assert pe.apply_cool_via_action(fake_run(""), lambda n: None, environ={})[0] is False


def test_the_toast_texts_never_use_em_dashes():
    from lhassa.observe.power_effects import critical_message

    for lang in ("en", "es"):
        for auto in ("off", "applied", "failed", "paused", "unavailable"):
            for current in ("saver", "cool"):
                for cs in (True, False):
                    text = critical_message(lang, temp_c=99, window_s=30, consumers=[("a", 1.0)], current=current,
                                            cool_supported=cs, auto=auto, previous="saver", detail="x")
                    assert "\u2014" not in text and "\u2013" not in text


def test_config_reads_auto_cool_from_the_power_advisor_section():
    from lhassa.observe.config import parse_config

    assert parse_config({"power_advisor": {"enabled": True}}).power.auto_cool is False
    assert parse_config({"power_advisor": {"enabled": True, "auto_cool": True}}).power.auto_cool is True


def test_system_effects_hands_the_toast_to_the_injected_sender():
    sent = []
    fx = SystemEffects(send=lambda text: sent.append(text) or True, language=lambda: "es")
    assert fx.notify("hola") is True and sent == ["hola"] and fx.language() == "es"
    assert SystemEffects().notify("x") is False  # no sender: observers may not import a shell


def test_the_cli_surface_sends_through_the_desktop_channel(monkeypatch):
    from lhassa.notify import desktop
    from lhassa.observe.surfaces.toast import send_desktop

    seen = []

    async def fake_send(self, text, *, level="info", config=None, **kw):
        seen.append((text, level))
        return True

    monkeypatch.setattr(desktop.DesktopChannel, "send", fake_send)
    assert send_desktop("The CPU is at 99 C: hot") is True
    assert seen == [("The CPU is at 99 C: hot", "critical")]

    async def boom(self, text, **kw):
        raise RuntimeError("no daemon")

    monkeypatch.setattr(desktop.DesktopChannel, "send", boom)
    assert send_desktop("x") is False
