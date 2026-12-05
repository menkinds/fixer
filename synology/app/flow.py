"""Live state for the home page: agent cards and flow glows. No secret, no prompt, no answer text.

Agent list: GBrain `GET {FIXER_GBRAIN_URL}/api/agents` (Bearer FIXER_GBRAIN_AGENTS_TOKEN) when both are set.
Else, or on any error, the built-in list. Active state comes from FIXER (running task, last_seen), not GBrain.
"""

import json
import os
import time
import urllib.request
from datetime import datetime, timezone

from . import db, usage
from .logging_setup import get_logger

log = get_logger("fixer.flow")

ACTIVE_SECONDS = 600  # a last_seen newer than this counts as active
GBRAIN_TIMEOUT = 4.0
CACHE_SECONDS = 30
MAX_AGENTS = 24

FALLBACK = (
    ("lucy", "루시", "검토, 머지, 질문 답변"),
    ("lara", "라라", "개인 작업 실행 (claude-hook)"),
    ("motoko", "모토코", "회사 작업 러너"),
    ("tachikoma", "타치코마", "작업 분배 (디스패처)"),
)
ALIASES = {"루시": "lucy", "lucy": "lucy", "라라": "lara", "lara": "lara", "모토코": "motoko", "motoko": "motoko",
           "타치코마": "tachikoma", "tachikoma": "tachikoma"}
NO_SAMPLE = {"motoko": "러너 연결 전", "tachikoma": "해당 없음"}
_cache: dict = {"key": None, "at": 0.0, "agents": None}


def _clip(v, n: int) -> str:
    return " ".join(v.split())[:n] if isinstance(v, str) else ""


def _gbrain_list() -> list[dict] | None:
    url = os.environ.get("FIXER_GBRAIN_URL", "").strip().rstrip("/")
    token = os.environ.get("FIXER_GBRAIN_AGENTS_TOKEN", "").strip()
    if not url or not token:
        return None
    key = (url, token)
    if _cache["key"] == key and time.monotonic() - _cache["at"] < CACHE_SECONDS:
        return _cache["agents"]
    agents = None
    try:
        req = urllib.request.Request(url + "/api/agents", headers={
            "Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": "fixer-home/0.1"})
        with urllib.request.urlopen(req, timeout=GBRAIN_TIMEOUT) as resp:  # noqa: S310 - URL from .env
            data = json.loads(resp.read(1 << 20))
        items = data.get("agents") if isinstance(data, dict) else data
        if isinstance(items, list):
            out = []
            for it in items[:MAX_AGENTS]:
                name = _clip(it.get("name"), 40) if isinstance(it, dict) else ""
                if not name:
                    out = []
                    break
                out.append({"name": name, "profile_summary": _clip(it.get("profile_summary"), 200),
                            "last_used": _clip(it.get("last_used"), 40)})
            agents = out or None
    except Exception as e:  # noqa: BLE001 - fall back to the built-in list
        log.warning("gbrain agents call failed: %s", type(e).__name__)
    _cache.update(key=key, at=time.monotonic(), agents=agents)
    return agents


def _kst(ts: str | None) -> str:
    from .ui import kst

    return kst(ts) if ts else ""


def _fresh(ts: str | None) -> bool:
    dt, now = db.parse_ts(ts), datetime.now(timezone.utc)
    return dt is not None and 0 <= (now - dt).total_seconds() < ACTIVE_SECONDS


def _usage(key: str) -> dict:
    u = {"percent": None, "reset": "", "note": "", "recorded_at": "", "text": NO_SAMPLE.get(key, "기록 없음")}
    pct = reset = note = rec = None
    if key == "lara":
        s = usage.latest()
        if s and s["five_util"] is not None:
            pct, rec, note = usage._pct(s["five_util"]), s["observed_at"], "5시간 창"
            reset = usage._reset_text(s["five_reset"])
    elif key in db.REPORT_AGENTS:
        s = db.latest_agent_usage(key)
        if s:
            pct, rec, note = s["percent_used"], s["recorded_at"], s["plan_note"] or ""
    if pct is None:
        return u
    left = max(0.0, 100 - pct)
    text = f"사용 {pct:g}% · 남음 {left:g}%" + (f" · 리셋 {reset}" if reset else "")
    u.update(percent=pct, reset=reset or "", note=note or "", recorded_at=rec or "", text=text)
    return u


def _counts() -> dict:
    conn = db.connect()
    try:
        running = [dict(r) for r in conn.execute(
            "SELECT id, title, lane FROM tasks WHERE status = 'running' ORDER BY updated_at")]
        open_q = conn.execute("SELECT COUNT(*) FROM questions WHERE status = 'open'").fetchone()[0]
        esc = conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE status = 'escalated'"
            " OR (title LIKE '[확인]%' AND status NOT IN ('done', 'closed', 'archived'))").fetchone()[0]
    finally:
        conn.close()
    return {"running": running, "open_q": open_q, "esc": esc}


def state() -> dict:
    seen, c = db.agents_seen(), _counts()
    for t in c["running"]:
        t["agent"] = db.LANE_BOT[t["lane"]]
    running_by = {t["agent"] for t in c["running"]}
    listed = _gbrain_list()
    base = [{"key": ALIASES.get(a["name"].lower(), ALIASES.get(a["name"], "")), **a} for a in listed] if listed else [
        {"key": k, "name": n, "profile_summary": p, "last_used": ""} for k, n, p in FALLBACK]
    agents = []
    for i, a in enumerate(base):
        key = a["key"] or f"x{i}"
        last_seen = seen.get(key) if key in db.AGENTS else None
        agents.append({
            "key": key, "name": a["name"], "profile_summary": a["profile_summary"],
            "active": key in running_by or _fresh(last_seen),
            "last_seen": last_seen, "last_seen_text": _kst(last_seen),
            "last_used": a["last_used"] or None, "last_used_text": _kst(a["last_used"]),
            "usage": _usage(key),
        })
    on = {a["key"] for a in agents if a["active"]}
    glow = set()
    if "lara" in running_by:
        glow |= {"lara", "hook"}
    if c["open_q"]:
        glow |= {"inbox", "webhook"}
    if c["esc"]:
        glow |= {"confirm", "you"}
    glow |= on & {"tachikoma", "lucy", "motoko", "lara"}
    glow = {"tachi" if g == "tachikoma" else g for g in glow}
    return {
        "agents": agents,
        "running": [{k: t[k] for k in ("id", "title", "lane", "agent")} for t in c["running"]],
        "open_questions": c["open_q"], "escalated": c["esc"],
        "scheduler_tick": seen.get("tachikoma"), "scheduler_tick_text": _kst(seen.get("tachikoma")),
        "glow": sorted(glow),
    }
