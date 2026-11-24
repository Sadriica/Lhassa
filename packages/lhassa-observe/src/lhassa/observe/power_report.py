# SPDX-License-Identifier: AGPL-3.0-or-later
"""``lhassa observe power report``: how good were the power proposals?

Reads the advisor's event logs (``observe/power/<day>.jsonl``) and compares what
Lhassa proposed with what the owner chose. Read only: it changes nothing.

Definitions (also in ``doc/observe.md``):

* *time under a suggestion*: seconds between consecutive events, per suggestion.
  A gap longer than ``MAX_GAP_S`` (the advisor was not running) is not counted.
* *agreed*: the owner moved to the profile that was suggested at that moment.
  *Prompt* agreement is the subset where the suggestion was at most ``window_min``
  minutes old, which separates "followed it" from "happened to pick it".
* *time agreement*: share of observed time in which the owner's profile equalled
  the suggestion.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from pathlib import Path
from typing import Any, Optional

from lhassa.observe.writer import observe_dir
from lhassa.record import read_log

MAX_GAP_S = 1500.0  # two heartbeats and a little


def _norm_reason(text: str) -> str:
    return re.sub(r"\d+(\.\d+)?", "N", text)


def load_events(records_dir: str | Path, instance_id: str, since: float) -> list[dict]:
    d = observe_dir(records_dir, instance_id) / "power"
    out: list[dict] = []
    try:
        files = sorted(d.glob("*.jsonl"))
    except OSError:
        return out
    for f in files:
        events, _ = read_log(f)
        out.extend(e for e in events if isinstance(e.get("ts"), (int, float)) and e["ts"] >= since)
    out.sort(key=lambda e: (e["ts"], e.get("seq", 0)))
    return out


def build_report(events: list[dict], *, days: float = 7.0, window_min: float = 10.0) -> dict[str, Any]:
    time_by_sug: Counter[str] = Counter()
    time_by_cur: Counter[str] = Counter()
    both = agree_time = 0.0
    matrix: dict[str, Counter[str]] = {}
    reasons: Counter[str] = Counter()
    changes = agreed = prompt = no_sug = suggestion_changes = 0
    sug: Optional[str] = None
    cur: Optional[str] = None
    last_ts: Optional[float] = None
    for e in events:
        ts, kind = float(e["ts"]), e.get("t")
        if last_ts is not None and 0 < ts - last_ts <= MAX_GAP_S:
            dt = ts - last_ts
            if sug:
                time_by_sug[sug] += dt
            if cur:
                time_by_cur[cur] += dt
            if sug and cur:
                both += dt
                if sug == cur:
                    agree_time += dt
        last_ts = ts
        if kind == "power_advisor":
            if e.get("state") == "stop":
                last_ts = None
            elif e.get("state") == "start":
                sug = cur = None  # a new run: the first decision restates both
            continue
        if kind == "policy_decision" and e.get("type") == "power_suggestion":
            sug = e.get("suggested") or sug
            cur = e.get("current") or cur
            suggestion_changes += 1
        elif kind == "power_heartbeat":
            sug = e.get("suggested") or sug
            cur = e.get("current") or cur
        elif kind == "owner_power_change":
            changes += 1
            cur = e.get("new") or cur
            at = e.get("suggestion_at_that_time")
            if not at:
                no_sug += 1
                continue
            matrix.setdefault(str(at), Counter())[str(e.get("new"))] += 1
            if e.get("agreed"):
                agreed += 1
                age = e.get("seconds_since_suggestion")
                if isinstance(age, (int, float)) and age <= window_min * 60:
                    prompt += 1
            else:
                for r in e.get("reasons") or []:
                    reasons[_norm_reason(str(r))] += 1
    judged = changes - no_sug
    return {
        "days": days,
        "window_min": window_min,
        "events": len(events),
        "suggestion_changes": suggestion_changes,
        "time_under_suggestion_s": {k: int(v) for k, v in sorted(time_by_sug.items())},
        "time_under_owner_profile_s": {k: int(v) for k, v in sorted(time_by_cur.items())},
        "time_agreement_pct": round(100.0 * agree_time / both, 1) if both else None,
        "owner_changes": changes,
        "owner_changes_without_suggestion": no_sug,
        "agreed": agreed,
        "agreed_pct": round(100.0 * agreed / judged, 1) if judged else None,
        "agreed_within_window": prompt,
        "matrix": {k: dict(sorted(v.items())) for k, v in sorted(matrix.items())},
        "disagreement_reasons": [{"reason": r, "n": n} for r, n in reasons.most_common(5)],
    }


def power_report(
    records_dir: str | Path, instance_id: str, *, days: float = 7.0, window_min: float = 10.0,
    now: Optional[float] = None,
) -> dict[str, Any]:
    now = time.time() if now is None else now
    return build_report(load_events(records_dir, instance_id, now - days * 86400), days=days, window_min=window_min)
