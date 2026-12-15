"""Event log (문서함) and the Telegram notice for owner questions.

record() writes one row. It sends a Telegram line only for kinds in TELEGRAM_KINDS. It never raises.
"""

import re
from datetime import datetime, timedelta, timezone

from . import db, telegram
from .logging_setup import get_logger

log = get_logger("fixer.events")

# Kinds that Lucy may report with report_event.
KINDS = ("pr_merged", "pr_closed", "deploy", "ci", "task_closed", "question_answered", "plan_approved",
         "priority_work", "cloudflare", "gbrain", "repo", "save", "routine_failed", "runner", "other")
# Kinds that FIXER writes by itself from MCP calls.
AUTO_KINDS = ("report_result", "answer_question", "approve_plan", "ask_owner", "withdraw_owner_question", "owner_answered", "status_change",
             "dispatched", "dispatch_failed")
# Only these kinds go to Telegram. The owner must answer an ask_owner question. Everything else stays in the 문서함.
TELEGRAM_KINDS = ("ask_owner",)
TAG_MAX = 8
RESULTS = ("ok", "fail", "skipped", "info")
NOTE_MAX = 500


def _clean(value, limit: int) -> str | None:
    text = " ".join(str(value or "").split())[:limit]
    return text or None


def clean_tags(tags) -> str | None:
    """Return a comma list of short tags. Accept a list or a comma text. Drop empty and repeated tags."""
    if isinstance(tags, str):
        tags = tags.split(",")
    out: list[str] = []
    for t in tags or []:
        t = "".join(ch for ch in str(t).strip().lower() if ch.isalnum() or ch in "-_.:/")[:40]
        if t and t not in out:
            out.append(t)
    return ",".join(out[:TAG_MAX]) or None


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
           notify: bool = True, tags=None) -> dict | None:
    """Store one event and notify. Return the row, or None when the write failed."""
    try:
        from .tachikoma import _scrub

        day = telegram.seoul_today()
        with db.immediate() as conn:
            cur = conn.execute(
                "INSERT INTO events (kind, task_id, repo, pr, result, note, actor, day, created_at, tags)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (kind, _clean(task_id, 40), _clean(repo, 120), _clean(pr, 300), result,
                 _scrub(_clean(note, NOTE_MAX) or "") or None, actor, day, db._now(), clean_tags(tags)))
            row = conn.execute("SELECT * FROM events WHERE id = ?", (cur.lastrowid,)).fetchone()
        ev = dict(row)
    except Exception as e:  # noqa: BLE001 - a log write must never break the tool call
        log.warning("event write failed: %s", type(e).__name__)
        return None
    if notify and kind in TELEGRAM_KINDS:
        telegram.send(line(ev))
    return ev


WEEKLY_USAGE_RE = re.compile(r"주간 사용량\s*([0-9]+(?:\.[0-9]+)?)\s*%")


def parse_weekly_usage(note) -> float | None:
    """Weekly usage percent written at the end of a note ("주간 사용량 41.5%"), or None. Last match wins."""
    found = WEEKLY_USAGE_RE.findall(note or "")
    if not found:
        return None
    n = float(found[-1])
    return n if 0 <= n <= 100 else None


RESET_RE = re.compile(r"리셋\s*:?\s*(?:[월화수목금토일]\S*\s*)?(\d{1,2})/(\d{1,2})\s+(\d{1,2}):(\d{2})")


def parse_reset(text, ref_unix: float) -> int | None:
    """Unix time of a "리셋 MM/DD HH:MM" (KST) in a note, or None. Last match wins.

    The year is the one of `ref_unix` (when the note was written); a date more than 180 days before it
    means the next year."""
    found = RESET_RE.findall(text or "")
    if not found:
        return None
    mo, d, h, mi = (int(x) for x in found[-1])
    kst = timezone(timedelta(hours=9))
    year = datetime.fromtimestamp(ref_unix, kst).year
    try:
        dt = datetime(year, mo, d, h, mi, tzinfo=kst)
        if dt.timestamp() < ref_unix - 180 * 86400:
            dt = dt.replace(year=year + 1)
    except ValueError:
        return None
    return int(dt.timestamp())


def usage_from_event(ev: dict, conn=None) -> bool:
    """Store one Lucy usage sample for a Lucy event whose note has a weekly usage. Once per event id."""
    if ev.get("actor") != "lucy":
        return False
    n = parse_weekly_usage(ev.get("note"))
    if n is None:
        return False
    sql = ("INSERT OR IGNORE INTO agent_usage (agent, percent_used, plan_note, recorded_at, event_id)"
           " VALUES ('lucy', ?, ?, ?, ?)")
    args = (n, "문서함 기록", ev["created_at"], ev["id"])
    at = db.parse_ts(ev["created_at"])
    reset = parse_reset(ev.get("note"), at.timestamp()) if at else None

    def store(c) -> bool:
        added = c.execute(sql, args).rowcount > 0
        if reset is not None:  # also fills rows stored before reset times were read
            c.execute("UPDATE agent_usage SET reset_at = ? WHERE event_id = ? AND reset_at IS NULL", (reset, ev["id"]))
        return added

    if conn is not None:
        return store(conn)
    with db.immediate() as c:
        return store(c)


def backfill_usage(conn) -> int:
    """Read every stored Lucy event once at start. Idempotent (event_id is unique). Never raises."""
    n = 0
    try:
        for r in conn.execute("SELECT id, actor, note, created_at FROM events WHERE actor = 'lucy'"
                              " AND note LIKE '%주간 사용량%' ORDER BY id").fetchall():
            n += usage_from_event({"id": r[0], "actor": r[1], "note": r[2], "created_at": r[3]}, conn)
        conn.commit()
    except Exception as e:  # noqa: BLE001
        log.warning("usage backfill failed: %s", type(e).__name__)
    return n


def last_reported_at(actor: str = "lucy") -> str | None:
    """Time of the newest event of an actor. Base for a silence check."""
    conn = db.connect()
    try:
        r = conn.execute("SELECT created_at FROM events WHERE actor = ? ORDER BY id DESC LIMIT 1", (actor,)).fetchone()
    finally:
        conn.close()
    return r[0] if r else None


Q_MAX = 100
KIND_LIST_MAX = 40
ACTOR_LIST_MAX = 20
# Korean label and Lucide icon for every kind the code writes. Unknown kinds print the raw text with a generic icon.
KIND_LABEL = {
    "pr_merged": ("PR 병합", "git-merge"), "pr_closed": ("PR 닫힘", "circle-x"), "pr_check": ("PR 검사", "git-pull-request"),
    "deploy": ("배포", "rocket"), "ci": ("CI", "activity"), "task_closed": ("작업 종료", "archive"),
    "task_created": ("작업 만듦", "plus"), "question_answered": ("질문 답변", "circle-help"),
    "plan_approved": ("계획 승인", "circle-check"), "priority_work": ("우선 작업", "flame"),
    "cloudflare": ("Cloudflare", "layers"), "gbrain": ("GBrain", "bot"), "repo": ("저장소", "github"),
    "save": ("저장", "save"), "routine_failed": ("루틴 실패", "triangle-alert"), "runner": ("러너", "play"),
    "other": ("기타", "ellipsis"), "report_result": ("결과 보고", "send"), "answer_question": ("질문 답변", "message-square"),
    "approve_plan": ("계획 승인", "circle-check"), "ask_owner": ("주인에게 질문", "circle-help"),
    "withdraw_owner_question": ("주인 질문 철회", "undo-2"), "owner_answered": ("주인 답변", "user-round-check"),
    "status_change": ("상태 변경", "refresh-cw"), "dispatched": ("라라에게 보냄", "send"),
    "dispatch_failed": ("보내기 실패", "triangle-alert"),
}
RESULT_LABEL = {"ok": ("성공", "check", "s-done"), "fail": ("실패", "circle-x", "s-failed"),
                "skipped": ("건너뜀", "minus", "s-skipped"), "info": ("정보", "info", "")}


def kind_label(kind: str) -> tuple[str, str]:
    return KIND_LABEL.get(kind, (kind, "scroll-text"))


def _like(text: str) -> str:
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def clean_q(q) -> str:
    return " ".join(str(q or "").split())[:Q_MAX]


def _where(task_id: str | None, tag: str | None, kind: str | None = None, result: str | None = None,
           actor: str | None = None, q: str | None = None) -> tuple[str, list]:
    conds, args = [], []
    if task_id:
        conds.append("e.task_id = ?"); args.append(task_id)
    if tag:
        conds.append("(',' || COALESCE(e.tags, '') || ',') LIKE ?"); args.append(f"%,{clean_tags(tag) or '-'},%")
    if kind:
        conds.append("e.kind = ?"); args.append(kind)
    if result in RESULTS:
        conds.append("e.result = ?"); args.append(result)
    if actor:
        conds.append("e.actor = ?"); args.append(actor)
    q = clean_q(q)
    if q:
        conds.append("(e.note LIKE ? ESCAPE '\\' OR e.repo LIKE ? ESCAPE '\\' OR e.pr LIKE ? ESCAPE '\\')")
        args.extend([_like(q)] * 3)
    return ("WHERE " + " AND ".join(conds)) if conds else "", args


def list_events(task_id: str | None = None, limit: int = 300, offset: int = 0, tag: str | None = None,
                kind: str | None = None, result: str | None = None, actor: str | None = None,
                q: str | None = None) -> list[dict]:
    """Newest first. SQL slices with LIMIT/OFFSET."""
    where, args = _where(task_id, tag, kind, result, actor, q)
    conn = db.connect()
    try:
        rows = conn.execute("SELECT e.*, t.title AS task_title, t.lane AS task_lane FROM events e"
                            f" LEFT JOIN tasks t ON t.id = e.task_id {where} ORDER BY e.id DESC LIMIT ? OFFSET ?",
                            (*args, limit, offset)).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def count_events(task_id: str | None = None, tag: str | None = None, kind: str | None = None,
                 result: str | None = None, actor: str | None = None, q: str | None = None) -> int:
    where, args = _where(task_id, tag, kind, result, actor, q)
    conn = db.connect()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM events e {where}", args).fetchone()[0]
    finally:
        conn.close()


def kind_options() -> list[str]:
    """Kinds that exist in the table, newest first, at most 40."""
    conn = db.connect()
    try:
        return [r[0] for r in conn.execute("SELECT kind FROM events GROUP BY kind ORDER BY MAX(id) DESC LIMIT ?",
                                           (KIND_LIST_MAX,)).fetchall()]
    finally:
        conn.close()


def actor_options() -> list[str]:
    """Actors that exist in the table, newest first, at most 20."""
    conn = db.connect()
    try:
        return [r[0] for r in conn.execute("SELECT actor FROM events GROUP BY actor ORDER BY MAX(id) DESC LIMIT ?",
                                           (ACTOR_LIST_MAX,)).fetchall()]
    finally:
        conn.close()


def group_events(rows: list[dict]) -> list[dict]:
    """Merge neighbours with the same day, task, kind, result and text into one row. Rows are newest first.
    Return the first (newest) row with `n` (how many) and `items` (all rows). Grouping works inside one page."""
    out: list[dict] = []
    last_key = None
    for ev in rows:
        key = (ev["day"], ev["task_id"], ev["kind"], ev["result"], ev["note"])
        if out and key == last_key:
            out[-1]["items"].append(ev)
            out[-1]["n"] += 1
        else:
            out.append({**ev, "n": 1, "items": [ev]})
            last_key = key
    return out


def recent_tags(limit: int = 12) -> list[str]:
    """The most used tags of the 300 newest tagged events (for the filter chips)."""
    conn = db.connect()
    try:
        rows = conn.execute("SELECT tags FROM events WHERE tags IS NOT NULL ORDER BY id DESC LIMIT 300").fetchall()
    finally:
        conn.close()
    count: dict[str, int] = {}
    for (tags,) in rows:
        for t in tags.split(","):
            count[t] = count.get(t, 0) + 1
    return [t for t, _ in sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]
