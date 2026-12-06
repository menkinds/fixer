"""Event log (문서함) and one-line Telegram notice for what Lucy did.

record() writes one row, then sends one Telegram line. It never raises.
"""

from . import db, telegram
from .logging_setup import get_logger

log = get_logger("fixer.events")

# Kinds that Lucy may report with report_event.
KINDS = ("pr_merged", "pr_closed", "deploy", "ci", "task_closed", "question_answered", "plan_approved",
         "priority_work", "cloudflare", "gbrain", "repo", "save", "routine_failed", "other")
# Kinds that FIXER writes by itself from MCP calls.
AUTO_KINDS = ("report_result", "answer_question", "approve_plan", "ask_owner", "withdraw_owner_question", "owner_answered", "status_change")
RESULTS = ("ok", "fail", "skipped", "info")
NOTE_MAX = 500


def _clean(value, limit: int) -> str | None:
    text = " ".join(str(value or "").split())[:limit]
    return text or None


def line(ev: dict) -> str:
    """One-line Telegram text. Secrets in the note are scrubbed."""
    from .tachikoma import _scrub  # late import: tachikoma imports telegram

    mark = {"ok": "OK", "fail": "FAIL", "skipped": "SKIP", "info": "INFO"}.get(ev["result"], ev["result"])
    parts = [f"FIXER {ev['actor']} {ev['kind']} {mark}"]
    for key in ("repo", "pr", "task_id"):
        if ev.get(key):
            parts.append(str(ev[key]))
    if ev.get("note"):
        parts.append("- " + _scrub(ev["note"])[:200])
    return " ".join(parts)


def record(kind: str, result: str, *, actor: str = "lucy", task_id=None, repo=None, pr=None, note=None,
           notify: bool = True) -> dict | None:
    """Store one event and notify. Return the row, or None when the write failed."""
    try:
        from .tachikoma import _scrub

        day = telegram.seoul_today()
        with db.immediate() as conn:
            cur = conn.execute(
                "INSERT INTO events (kind, task_id, repo, pr, result, note, actor, day, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (kind, _clean(task_id, 40), _clean(repo, 120), _clean(pr, 300), result,
                 _scrub(_clean(note, NOTE_MAX) or "") or None, actor, day, db._now()))
            row = conn.execute("SELECT * FROM events WHERE id = ?", (cur.lastrowid,)).fetchone()
        ev = dict(row)
    except Exception as e:  # noqa: BLE001 - a log write must never break the tool call
        log.warning("event write failed: %s", type(e).__name__)
        return None
    if notify:
        telegram.send(line(ev))
    return ev


def last_reported_at(actor: str = "lucy") -> str | None:
    """Time of the newest event of an actor. Base for a silence check."""
    conn = db.connect()
    try:
        r = conn.execute("SELECT created_at FROM events WHERE actor = ? ORDER BY id DESC LIMIT 1", (actor,)).fetchone()
    finally:
        conn.close()
    return r[0] if r else None


def list_events(task_id: str | None = None, limit: int = 300, offset: int = 0) -> list[dict]:
    """Newest first. SQL slices with LIMIT/OFFSET."""
    where, args = ("WHERE e.task_id = ?", [task_id]) if task_id else ("", [])
    conn = db.connect()
    try:
        rows = conn.execute("SELECT e.*, t.title AS task_title, t.lane AS task_lane FROM events e"
                            f" LEFT JOIN tasks t ON t.id = e.task_id {where} ORDER BY e.id DESC LIMIT ? OFFSET ?",
                            (*args, limit, offset)).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def count_events(task_id: str | None = None) -> int:
    conn = db.connect()
    try:
        if task_id:
            return conn.execute("SELECT COUNT(*) FROM events WHERE task_id = ?", (task_id,)).fetchone()[0]
        return conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    finally:
        conn.close()
