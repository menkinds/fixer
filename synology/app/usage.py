"""Lara hook subscription usage: samples, thresholds, Telegram alerts.

Source: the `quota` object of the hook job JSON that the scheduler already reads.
`utilization` is a fraction used (0.0-1.0). Used percent = utilization * 100.
Samples go to SQLite. Alerts go through telegram.send (once per key per Seoul day).
This module makes no HTTP call. Never log secrets, job prompts, or URLs.
"""

import statistics
from datetime import timedelta

from . import db, telegram
from .config import Settings
from .logging_setup import get_logger

log = get_logger("fixer.usage")

KEEP_DAYS = 60
SKIP_SAME_SECONDS = 600
BASELINE_MIN_AGE = timedelta(hours=24)
BASELINE_MIN_SAMPLES = 4
BASELINE_MIN_VALUE = 0.05
WINDOWS = {"five_hour": ("five", "5시간"), "seven_day": ("seven", "주간")}


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse(quota) -> dict | None:
    """Return {five_util, five_reset, seven_util, seven_reset} or None when no window has a number."""
    if not isinstance(quota, dict):
        return None
    out: dict = {}
    for name, (short, _) in WINDOWS.items():
        w = quota.get(name)
        util = _num(w.get("utilization")) if isinstance(w, dict) else None
        reset = _num(w.get("resets_at")) if isinstance(w, dict) else None
        if util is None:
            util, reset = None, None
        out[f"{short}_util"] = util
        out[f"{short}_reset"] = int(reset) if reset and reset > 0 else None
    return out if out["five_util"] is not None or out["seven_util"] is not None else None


def _pct(util: float) -> float:
    return round(util * 100, 6)


def record(sample: dict, job_id: str | None) -> None:
    """Store one sample. Skip when equal to the last one and that one is under 10 minutes old."""
    now = db._now()
    cols = ("five_util", "five_reset", "seven_util", "seven_reset")
    with db.immediate() as conn:
        last = conn.execute("SELECT * FROM usage_samples ORDER BY id DESC LIMIT 1").fetchone()
        if last is not None and all(last[c] == sample[c] for c in cols):
            at, cur = db.parse_ts(last["observed_at"]), db.parse_ts(now)
            if at and cur and (cur - at).total_seconds() < SKIP_SAME_SECONDS:
                return
        conn.execute(
            "INSERT INTO usage_samples (observed_at, job_id, five_util, five_reset, seven_util, seven_reset)"
            " VALUES (?, ?, ?, ?, ?, ?)", (now, job_id, *(sample[c] for c in cols)))
        cutoff = (db.parse_ts(now) - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
        conn.execute("DELETE FROM usage_samples WHERE observed_at < ?", (cutoff,))


def latest() -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM usage_samples ORDER BY id DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    return dict(r) if r else None


def baseline(window: str) -> float | None:
    """Median utilization of samples at least 24 h old with utilization > 0. None under 4 samples."""
    col = f"{WINDOWS[window][0]}_util"
    cutoff = (db.parse_ts(db._now()) - BASELINE_MIN_AGE).isoformat(timespec="seconds")
    conn = db.connect()
    try:
        vals = [r[0] for r in conn.execute(
            f"SELECT {col} FROM usage_samples WHERE observed_at <= ? AND {col} > 0", (cutoff,))]
    finally:
        conn.close()
    return statistics.median(vals) if len(vals) >= BASELINE_MIN_SAMPLES else None


def _reset_text(reset: int | None) -> str:
    if not reset:
        return ""
    from .ui import kst  # late import: ui imports this module

    return kst(db.ts_from_unix(reset))


def decide(sample: dict, settings: Settings) -> list[dict]:
    """Return every alert whose condition holds: [{key, text, label}]. No send, no dedup."""
    found = []
    seven = sample.get("seven_util")
    if seven is not None and _pct(seven) >= settings.usage_alert_pct:
        found.append({"key": "usage:seven_day:pct", "reset": sample.get("seven_reset"),
                      "head": f"주간 한도 {_pct(seven):g}% (임계 {settings.usage_alert_pct:g}%)"})
    for name, (short, label) in WINDOWS.items():
        util = sample.get(f"{short}_util")
        base = baseline(name) if util is not None else None
        if util is None or base is None or base < BASELINE_MIN_VALUE:
            continue
        if util >= settings.usage_alert_ratio * base:
            found.append({"key": f"usage:{name}:ratio", "reset": sample.get(f"{short}_reset"),
                          "head": f"{label} 평소의 {util / base:.1f}배 (현재 {_pct(util):g}%, 평소 {_pct(base):g}%,"
                                  f" 임계 {settings.usage_alert_ratio:g}배)"})
    for a in found:
        r = _reset_text(a["reset"])
        a["text"] = f"FIXER 사용량: {a['head']}." + (f" 리셋 {r}" if r else "")
    return found


def observe(job_id: str | None, data: dict, settings: Settings) -> bool:
    """Record the quota of one hook job and send alerts. Return True when quota was present. Never raise."""
    try:
        sample = parse(data.get("quota"))
        if sample is None:
            return False
        record(sample, job_id)
        for a in decide(sample, settings):
            telegram.send(a["text"], a["key"])
        return True
    except Exception as e:  # noqa: BLE001 - usage must not break the scheduler
        log.warning("usage observe failed: %s", type(e).__name__)
        return False


def view(sample: dict | None) -> dict | None:
    """Values for the personal page."""
    if sample is None:
        return None
    f = lambda u: "-" if u is None else f"{_pct(u):g}"  # noqa: E731
    return {"five_pct": f(sample["five_util"]), "five_reset": _reset_text(sample["five_reset"]),
            "seven_pct": f(sample["seven_util"]), "seven_reset": _reset_text(sample["seven_reset"])}


def report_lines() -> list[str]:
    from .config import load_settings

    s = load_settings()
    sample = latest()
    if sample is None:
        return ["usage: no sample yet"]
    v = view(sample)
    lines = [f"sample {sample['observed_at']}",
             f"five_hour used {v['five_pct']}% reset {v['five_reset'] or '-'}",
             f"seven_day used {v['seven_pct']}% reset {v['seven_reset'] or '-'}",
             f"threshold pct {s.usage_alert_pct:g} ratio {s.usage_alert_ratio:g}"]
    firing = {a["key"] for a in decide(sample, s)}
    for key in ("usage:seven_day:pct", "usage:seven_day:ratio", "usage:five_hour:ratio"):
        lines.append(f"{key} {'would fire' if key in firing else 'quiet'}")
    return lines
