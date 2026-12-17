"""Lara hook subscription usage: samples, thresholds, Telegram alerts.

Source: the `quota` object of the hook job JSON that the scheduler already reads.
`utilization` is a fraction used (0.0-1.0). Used percent = utilization * 100.
Samples go to SQLite. Alerts go through telegram.send (once per key per Seoul day).
This module makes no HTTP call. Never log secrets, job prompts, or URLs.
"""

import statistics
from datetime import datetime, timedelta, timezone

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


RANGES = {"1": 1, "7": 7, "30": 30}
CHART_W, CHART_H = 640, 200


def series(days: int) -> list[dict]:
    """Samples of the last `days` days, oldest first: [{t (unix), five, seven}] with percent values or None."""
    cutoff = (db.parse_ts(db._now()) - timedelta(days=days)).isoformat(timespec="seconds")
    conn = db.connect()
    try:
        rows = conn.execute("SELECT observed_at, five_util, seven_util FROM usage_samples"
                            " WHERE observed_at >= ? ORDER BY id", (cutoff,)).fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        at = db.parse_ts(r["observed_at"])
        if at is None:
            continue
        out.append({"t": at.timestamp(), "at": r["observed_at"],
                    "five": None if r["five_util"] is None else _pct(r["five_util"]),
                    "seven": None if r["seven_util"] is None else _pct(r["seven_util"])})
    return out


def lucy_series(days: int) -> list[dict]:
    """Lucy self-reported samples of the last `days` days, oldest first: [{t (unix), lucy}] in percent."""
    cutoff = (db.parse_ts(db._now()) - timedelta(days=days)).isoformat(timespec="seconds")
    out = []
    for r in db.agent_usage_since("lucy", cutoff):
        at = db.parse_ts(r["recorded_at"])
        if at is not None:
            out.append({"t": at.timestamp(), "lucy": r["percent_used"]})
    return out


def chart_points(points: list[dict], key: str, span: tuple[float, float] | None = None) -> str:
    """SVG polyline `points` string for one series. Y is 0-100 percent, X is time over the shown span.

    `span` is (t0, t1). Pass one span for all series so they share the same time axis."""
    pts = [p for p in points if p.get(key) is not None]
    if not pts:
        return ""
    t0, t1 = span if span else (points[0]["t"], points[-1]["t"])
    span = (t1 - t0) or 1.0
    coords = []
    for p in pts:
        x = round((p["t"] - t0) / span * CHART_W, 1) if t1 > t0 else CHART_W / 2
        y = round(CHART_H - min(max(p[key], 0), 100) / 100 * CHART_H, 1)
        coords.append(f"{x:g},{y:g}")
    return " ".join(coords)


def daily_peaks(points: list[dict]) -> list[dict]:
    """Peak percent per Seoul day: [{day, five, seven}], newest first."""
    from datetime import datetime, timezone

    kst = timezone(timedelta(hours=9))
    days: dict[str, dict] = {}
    for p in points:
        d = datetime.fromtimestamp(p["t"], kst).strftime("%m-%d")
        row = days.setdefault(d, {"day": d, "five": None, "seven": None})
        for k in ("five", "seven"):
            if p[k] is not None and (row[k] is None or p[k] > row[k]):
                row[k] = p[k]
    return [{"day": r["day"], "five": "-" if r["five"] is None else f"{r['five']:g}",
             "seven": "-" if r["seven"] is None else f"{r['seven']:g}"} for r in reversed(list(days.values()))]


# ---- chart model for /usage: axes, series, reset and spike marks, summary cards ---------------------

PLOT = {"w": 720, "h": 280, "l": 46, "r": 14, "t": 14, "b": 34}
RESET_MERGE_SECONDS = 600  # reset times closer than this are one reset (the quota API jitters by seconds)
SPIKE_RISE = 30.0  # a rise of more than 30 points between two samples is a spike
KST_TZ = timezone(timedelta(hours=9))
STALE_HOURS = 48  # a series whose newest sample is older than this is flagged stale
# Color tokens from static/theme.css: Lara cyan, Lucy magenta, Motoko yellow.
AGENT_COLORS = {"lara": "var(--neon-cyan)", "lucy": "var(--neon-magenta)", "motoko": "var(--neon-yellow)",
                "muse": "var(--neon-green)"}
# Lara's 5-hour line is a lighter cyan than her weekly line (theme tokens only, no hex literal).
SERIES_COLORS = {"lara-five": "color-mix(in srgb, var(--neon-cyan) 45%, var(--bg))"}
TAIL_MIN_PERCENT = 95.0  # a series this full at its last sample is held flat until its reset


def path_coords(pts, resets, reset_at, now) -> list[tuple[float, float]]:
    """Path vertices (t, v) of one series: real samples plus synthetic hold/drop vertices at stored resets.

    Between two samples with stored reset(s) R (t1 < R <= t2): hold to (R, v_prev), drop to (R, 0), then on.
    After the last sample (only when it is >= 95%): hold to now, or hold to the reset and drop when it has passed."""
    out: list[tuple[float, float]] = []
    for t, v in pts:
        if out:
            pt, pv = out[-1][0], out[-1][1]
            for r in resets:
                if pt < r <= t:
                    out += [(r, pv), (r, 0.0)]
                    pv = 0.0
        out.append((t, v))
    t_last, v_last = pts[-1]
    if v_last >= TAIL_MIN_PERCENT and reset_at and reset_at > t_last:
        if now < reset_at:
            out.append((now, v_last))
        else:
            out += [(reset_at, v_last), (reset_at, 0.0), (now, 0.0)]
    return out


def agent_series(agent: str, days: int) -> list[dict]:
    """Self-reported samples of one agent, oldest first: [{t (unix), v (percent)}]."""
    cutoff = (db.parse_ts(db._now()) - timedelta(days=days)).isoformat(timespec="seconds")
    out = []
    for r in db.agent_usage_since(agent, cutoff):
        at = db.parse_ts(r["recorded_at"])
        if at is not None and isinstance(r["percent_used"], (int, float)):
            out.append({"t": at.timestamp(), "v": float(r["percent_used"])})
    return out


def x_ticks(t0: float, t1: float, days: int) -> list[dict]:
    """Axis ticks over [t0, t1]: every 6 hours (HH시) for the 1-day range, else every day (MM/DD), KST."""
    step = 6 * 3600 if days <= 1 else 86400
    fmt = "%H시" if days <= 1 else "%m/%d"
    t = datetime.fromtimestamp(t0, KST_TZ).replace(minute=0, second=0, microsecond=0)
    if days > 1:
        t = t.replace(hour=0)
    else:
        t = t.replace(hour=(t.hour // 6) * 6)
    cur = t.timestamp()
    while cur < t0:
        cur += step
    if days > 7:  # 30 days: label every 5th day so the labels do not touch
        step *= 5
    out = []
    while cur <= t1:
        out.append({"t": cur, "label": datetime.fromtimestamp(cur, KST_TZ).strftime(fmt)})
        cur += step
    return out


def _unix(v) -> int | None:
    """Stored reset time as unix seconds (a value in milliseconds is scaled down). None when empty."""
    if not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
        return None
    return int(v / 1000) if v > 1e11 else int(v)


def lara_resets(col: str, t0: float, t1: float) -> list[int]:
    """Distinct stored reset times (unix) of one Lara window inside [t0, t1]. `col` is five_reset or seven_reset."""
    assert col in ("five_reset", "seven_reset")
    conn = db.connect()
    try:
        rows = conn.execute(f"SELECT DISTINCT {col} FROM usage_samples WHERE {col} IS NOT NULL").fetchall()
    finally:
        conn.close()
    return sorted({u for r in rows if (u := _unix(r[0])) is not None and t0 <= u <= t1})


def merge_close(times: list[int]) -> list[int]:
    """Keep the first of each run of times that are less than RESET_MERGE_SECONDS apart."""
    out: list[int] = []
    for t in sorted(times):
        if not out or t - out[-1] >= RESET_MERGE_SECONDS:
            out.append(t)
    return out


def reset_lines(days: int, t0: float, t1: float) -> list[tuple[str, str, list[int]]]:
    """Real stored reset times inside the shown span: [(series key, label, [unix])]. No guessing from drops.

    Lara 5-hour resets only on the 1-day view (on 7 and 30 days they would be a wall of lines)."""
    out = [("lara-seven", "라라 주간", merge_close(lara_resets("seven_reset", t0, t1)))]
    if days <= 1:
        out.append(("lara-five", "라라 5시간", merge_close(lara_resets("five_reset", t0, t1))))
    lucy = [u for v in db.agent_resets_between("lucy", int(t0), int(t1) + 1) if (u := _unix(v)) is not None]
    out.append(("lucy", "루시", merge_close(lucy)))
    muse = [u for v in db.agent_resets_between("muse", int(t0), int(t1) + 1) if (u := _unix(v)) is not None]
    out.append(("muse", "미우", merge_close(muse)))
    return out


def _fmt_time(t: float) -> str:
    return datetime.fromtimestamp(t, KST_TZ).strftime("%m/%d %H:%M KST")


def chart_model(days: int, now_unix: float | None = None) -> dict:
    """Everything the template draws. Series with no samples get `n == 0` and no `path`."""
    p = PLOT
    t1 = now_unix if now_unix is not None else db.parse_ts(db._now()).timestamp()
    t0 = t1 - days * 86400
    pw, ph = p["w"] - p["l"] - p["r"], p["h"] - p["t"] - p["b"]
    X = lambda t: round(p["l"] + (min(max(t, t0), t1) - t0) / (t1 - t0) * pw, 1)  # noqa: E731
    Y = lambda v: round(p["t"] + ph - min(max(v, 0), 100) / 100 * ph, 1)  # noqa: E731

    lara = series(days)
    last = latest() or {}
    lucy_reset = _unix(db.latest_agent_reset("lucy"))
    # Stored resets for the paths (always the full list, whatever reset_lines shows for this range).
    agent_r = lambda a: merge_close([u for v in db.agent_resets_between(a, int(t0), int(t1) + 1)  # noqa: E731
                                     if (u := _unix(v)) is not None])
    path_resets = {"lara-seven": merge_close(lara_resets("seven_reset", t0, t1)),
                   "lara-five": merge_close(lara_resets("five_reset", t0, t1)),
                   "lucy": agent_r("lucy"), "muse": agent_r("muse"), "motoko": []}
    raw = [
        ("lara-seven", "라라 주간", "lara", "", [(s["t"], s["seven"]) for s in lara if s["seven"] is not None],
         _unix(last.get("seven_reset"))),
        ("lara-five", "라라 5시간", "lara", "6 3", [(s["t"], s["five"]) for s in lara if s["five"] is not None],
         _unix(last.get("five_reset"))),
        ("lucy", "루시", "lucy", "", [(s["t"], s["v"]) for s in agent_series("lucy", days)], lucy_reset),
        ("motoko", "모토코", "motoko", "", [(s["t"], s["v"]) for s in agent_series("motoko", days)], None),
        ("muse", "미우", "muse", "", [(s["t"], s["v"]) for s in agent_series("muse", days)],
         _unix(db.latest_agent_reset("muse"))),
    ]
    out = []
    for key, label, agent, dash, pts, reset_at in raw:
        item = {"key": key, "label": label, "agent": agent, "color": SERIES_COLORS.get(key, AGENT_COLORS[agent]), "dash": dash,
                "n": len(pts), "path": "", "points": [], "cur": None, "max": None, "reset_text": "—",
                "last_at": None, "age_min": None, "stale": False}
        if pts:
            prev = None
            for t, v in pts:
                x, y = X(t), Y(v)
                tip = f"{label} {v:g}% · {_fmt_time(t)}"
                spike = prev is not None and v - prev > SPIKE_RISE
                if spike:
                    tip += f" · 급증 +{v - prev:g}p"
                item["points"].append({"x": x, "y": y, "tip": tip, "spike": spike})
                prev = v
            verts = path_coords(pts, path_resets[key], reset_at, t1)
            item["path"] = "M" + " L".join(f"{X(t):g},{Y(v):g}" for t, v in verts)
            item["last_at"] = datetime.fromtimestamp(pts[-1][0], timezone.utc).isoformat(timespec="seconds")
            item["age_min"] = int((t1 - pts[-1][0]) // 60)
            item["stale"] = item["age_min"] > STALE_HOURS * 60
            item["cur"], item["max"] = f"{pts[-1][1]:g}", f"{max(v for _, v in pts):g}"
            if reset_at:
                item["reset_text"] = _fmt_time(reset_at)
        out.append(item)
    colors = {i["key"]: i["color"] for i in out}
    resets = []
    for row, (key, label, times) in enumerate(reset_lines(days, t0, t1)):
        for t in times:
            resets.append({"x": X(t), "key": key, "label": label, "color": colors[key], "row": row,
                           "tip": f"{label} 리셋 {_fmt_time(t)}"})
    return {"series": out, "resets": resets, "plot": p, "x0": p["l"], "x1": p["w"] - p["r"],
            "y_ticks": [{"label": f"{v}%", "y": Y(v)} for v in (0, 25, 50, 75, 100)],
            "x_ticks": [{"x": X(t["t"]), "label": t["label"]} for t in x_ticks(t0, t1, days)],
            "n": sum(s["n"] for s in out)}
