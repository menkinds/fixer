"""Read-only Miu (agent key "muse") status. Database and environment only, no network call."""

import logging
from datetime import datetime, timedelta, timezone

from . import db, question_route

log = logging.getLogger("fixer.muse_status")

STALE_CALL_HOURS = 24

BADGES = {
    "ok": {"label": "정상", "icon": "check"},
    "warn": {"label": "주의", "icon": "clock"},
    "alert": {"label": "경고", "icon": "triangle-alert"},
}


def compute_state(set_up: bool, open_count: int, oldest_wait_min: float | None, last_call_age_hours: float | None,
                  timeout_min: int) -> dict:
    """Pure rule. Return {"level": ok|warn|alert, "label", "icon", "reason"}."""
    def out(level: str, reason: str = "") -> dict:
        return {"level": level, **BADGES[level], "reason": reason}

    if not set_up:
        return out("alert", "알림 경로가 없어 미우가 질문을 모릅니다.")
    if open_count > 0:
        if last_call_age_hours is None or last_call_age_hours > STALE_CALL_HOURS:
            return out("alert", "열린 질문이 있는데 미우의 마지막 MCP 호출이 24시간이 넘었거나 없습니다.")
        if oldest_wait_min is not None and oldest_wait_min > 2 * timeout_min:
            return out("alert", f"가장 오래된 질문이 제한 시간({timeout_min}분)의 2배보다 오래 기다렸습니다.")
        if oldest_wait_min is not None and oldest_wait_min > timeout_min:
            return out("warn", f"가장 오래된 질문이 제한 시간({timeout_min}분)보다 오래 기다렸습니다.")
    return out("ok")


def _parse(v: str | None) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _counts(now: datetime) -> dict:
    since = (now - timedelta(hours=24)).isoformat(timespec="seconds")
    conn = db.connect()
    try:
        open_n, oldest = conn.execute(
            "SELECT COUNT(*), MIN(COALESCE(muse_sent_at, created_at)) FROM questions"
            " WHERE status = 'open' AND route_to = 'muse'").fetchone()
        answered = conn.execute(
            "SELECT COUNT(*) FROM questions WHERE status = 'answered' AND route_to = 'muse' AND answered_at >= ?",
            (since,)).fetchone()[0]
        timed_out = conn.execute(
            "SELECT COUNT(*) FROM events WHERE created_at >= ? AND note LIKE ?",
            (since, question_route.MUSE_TIMEOUT_NOTE.replace("{minutes}", "%") + "%")).fetchone()[0]
        seen = conn.execute("SELECT seen_at FROM agent_seen WHERE agent = 'muse'").fetchone()
    finally:
        conn.close()
    return {"open": open_n, "oldest": oldest, "answered": answered, "timed_out": timed_out,
            "last_call": seen[0] if seen else None}


def view(now: datetime | None = None) -> dict:
    """Everything the card needs. A database error gives {"error": True, "state": None}. Never raises."""
    now = now or datetime.now(timezone.utc)
    timeout = question_route.muse_timeout_min()
    try:
        set_up = question_route.muse_set_up()
        c = _counts(now)
    except Exception as e:  # noqa: BLE001 - the page must still render
        log.warning("muse status read failed: %s", type(e).__name__)
        return {"error": True, "state": None}
    oldest_dt = _parse(c["oldest"])
    wait = max(0.0, (now - oldest_dt).total_seconds() / 60) if oldest_dt else None
    last = _parse(c["last_call"])
    age_h = max(0.0, (now - last).total_seconds() / 3600) if last else None
    return {"error": False, "set_up": set_up, "last_call": c["last_call"] if last else None, "open": c["open"],
            "oldest_wait_min": int(wait) if wait is not None else None, "timeout_min": timeout,
            "answered_24h": c["answered"], "timed_out_24h": c["timed_out"],
            "state": compute_state(set_up, c["open"], wait, age_h, timeout)}
