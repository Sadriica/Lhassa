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
    assert "cool mode" in text and "—" not in text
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
    assert "modo cool" in fx.toasts[0] and "—" not in fx.toasts[0]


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
