"""SQLite access. The database file is {FIXER_DATA_DIR}/fixer.db."""

import os
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import DEFAULTS, load_settings

LANES = ("personal", "company")
STATUSES = (
    "new", "held", "prep", "approved", "queued", "running",
    "done", "failed", "escalated", "closed", "archived",
)
TRIAGES = ("now", "later", "prep")
# A task in these statuses may still change status because of triage.
TRIAGE_OPEN = ("new", "held", "prep")

# Columns added after version 0.2.0. init_db adds them to an old database.
NEW_COLUMNS = (
    ("repo", "TEXT"), ("prompt", "TEXT"), ("job_id", "TEXT"), ("dispatch_status", "TEXT"),
    ("dispatched_at", "TEXT"), ("dispatch_note", "TEXT"), ("retry_count", "INTEGER NOT NULL DEFAULT 0"),
    ("claimed_by", "TEXT"), ("pr_url", "TEXT"), ("result_note", "TEXT"),
    ("next_attempt_at", "TEXT"), ("resume_status", "TEXT"),
    ("due", "TEXT"), ("timeout_min", "INTEGER"), ("base", "TEXT"), ("sent_prompt", "TEXT"),
)
MAX_SENDS = 3
LANE_BOT = {"personal": "lara", "company": "motoko"}
_BASE = re.compile(r"^[A-Za-z0-9._/-]+$")
_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

_SCHEMA = Path(__file__).with_name("schema.sql")
_ready: set[str] = set()


class TaskError(Exception):
    """A rule violation. `code` is an HTTP status the callers can use."""

    def __init__(self, message: str, code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.code = code


def db_path() -> Path:
    data_dir = os.environ.get("FIXER_DATA_DIR") or DEFAULTS["FIXER_DATA_DIR"]
    return Path(data_dir) / "fixer.db"


def init_db() -> None:
    """Create the directory and apply the schema."""
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.executescript(_SCHEMA.read_text(encoding="utf-8"))
        have = {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}
        for name, decl in NEW_COLUMNS:
            if name not in have:
                conn.execute(f"ALTER TABLE tasks ADD COLUMN {name} {decl}")
        conn.commit()
    finally:
        conn.close()
    _ready.add(str(path))


def connect() -> sqlite3.Connection:
    if str(db_path()) not in _ready or not db_path().exists():
        init_db()
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_ts(text: str | None) -> datetime | None:
    """Parse a stored UTC ISO time. Return None when it is empty or bad."""
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def ts_from_unix(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds")


def ts_after(seconds: float) -> str:
    """UTC ISO time `seconds` after now (now comes from `_now`, so tests can move time)."""
    return (parse_ts(_now()) + timedelta(seconds=seconds)).isoformat(timespec="seconds")  # type: ignore[operator]


def backoff_seconds(count: int) -> int:
    """Wait after the nth failure (count starts at 1). The last value repeats."""
    steps = load_settings().retry_backoff
    return steps[min(max(count, 1), len(steps)) - 1]


def _row(r: sqlite3.Row) -> dict:
    keys = ("id", "lane", "title", "body", "status", "triage", "created_at", "updated_at", "repo", "prompt",
            "job_id", "dispatch_status", "dispatched_at", "dispatch_note", "retry_count", "claimed_by",
            "pr_url", "result_note", "next_attempt_at", "resume_status", "source_key", "due",
            "timeout_min", "base", "sent_prompt")
    return {k: r[k] for k in keys}


def norm_triage(value) -> str | None:
    if value in (None, ""):
        return None
    if value not in TRIAGES:
        raise TaskError("triage must be empty, now, later, or prep", 400)
    return value


def norm_title(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TaskError("title is required", 400)
    return value.strip()


def norm_body(value) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TaskError("body must be text", 400)
    return value


def norm_repo(value) -> str | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not _REPO.match(value.strip()):
        raise TaskError("repo must look like owner/name", 400)
    return value.strip()


def norm_prompt(value) -> str | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise TaskError("prompt must be text", 400)
    return value


def norm_timeout(value) -> int | None:
    """Hook time limit in minutes, 10 to 120. Empty means: use the env default."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise TaskError("timeout_min must be a whole number from 10 to 120", 400)
    try:
        minutes = int(value)
    except ValueError:
        raise TaskError("timeout_min must be a whole number from 10 to 120", 400)
    if not 10 <= minutes <= 120:
        raise TaskError("timeout_min must be a whole number from 10 to 120", 400)
    return minutes


def norm_base(value) -> str | None:
    """Base branch name. Empty means: use main."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise TaskError("base must be text", 400)
    value = value.strip()
    if not value:
        return None
    if not _BASE.match(value):
        raise TaskError("base must be a branch name (letters, digits, . _ / -)", 400)
    return value


def _status_after_triage(status: str, triage: str | None) -> str:
    if triage is None or status not in TRIAGE_OPEN:
        return status
    return {"later": "held", "prep": "prep", "now": "new"}[triage]


def create_task(lane: str, title, body=None, triage=None, repo=None, prompt=None, timeout_min=None,
                base=None) -> dict:
    if lane not in LANES:
        raise TaskError("lane must be personal or company", 400)
    title, body, triage = norm_title(title), norm_body(body), norm_triage(triage)
    repo, prompt = norm_repo(repo), norm_prompt(prompt)
    timeout_min, base = norm_timeout(timeout_min), norm_base(base)
    now = _now()
    task_id = uuid.uuid4().hex
    status = _status_after_triage("new", triage)
    with connect() as conn:
        conn.execute(
            "INSERT INTO tasks (id, lane, title, body, status, triage, created_at, updated_at, repo, prompt,"
            " timeout_min, base) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (task_id, lane, title, body or None, status, triage, now, now, repo, prompt, timeout_min, base),
        )
    return get_task(task_id)  # type: ignore[return-value]


def get_task(task_id: str) -> dict | None:
    conn = connect()
    try:
        r = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    finally:
        conn.close()
    return _row(r) if r else None


def list_tasks(lane: str) -> list[dict]:
    if lane not in LANES:
        raise TaskError("lane must be personal or company", 400)
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT * FROM tasks WHERE lane = ? ORDER BY created_at DESC, rowid DESC", (lane,)
        ).fetchall()
    finally:
        conn.close()
    return [_row(r) for r in rows]


def update_task(task_id: str, fields: dict) -> dict:
    """Edit title, body, triage, repo, prompt. `fields` holds only keys the caller sent."""
    task = get_task(task_id)
    if task is None:
        raise TaskError("task not found", 404)
    title, body, triage, status = task["title"], task["body"], task["triage"], task["status"]
    if "title" in fields:
        title = norm_title(fields["title"])
    if "body" in fields:
        body = norm_body(fields["body"]) or None
    if "triage" in fields:
        triage = norm_triage(fields["triage"])
        status = _status_after_triage(status, triage)
    repo, prompt = task["repo"], task["prompt"]
    if "repo" in fields:
        repo = norm_repo(fields["repo"])
    if "prompt" in fields:
        prompt = norm_prompt(fields["prompt"])
    timeout_min, base = task["timeout_min"], task["base"]
    if "timeout_min" in fields:
        timeout_min = norm_timeout(fields["timeout_min"])
    if "base" in fields:
        base = norm_base(fields["base"])
    # A changed spec input makes an old sent_prompt stale: drop it so the next send builds a new one.
    stale = (title, body, repo, prompt, base) != (task["title"], task["body"], task["repo"], task["prompt"],
                                                  task["base"])
    with connect() as conn:
        conn.execute(
            "UPDATE tasks SET title = ?, body = ?, triage = ?, status = ?, repo = ?, prompt = ?,"
            " timeout_min = ?, base = ?, sent_prompt = CASE WHEN ? THEN NULL ELSE sent_prompt END,"
            " updated_at = ? WHERE id = ?",
            (title, body, triage, status, repo, prompt, timeout_min, base, stale, _now(), task_id),
        )
    return get_task(task_id)  # type: ignore[return-value]


def approve_task(task_id: str) -> dict:
    with connect() as conn:
        cur = conn.execute(
            "UPDATE tasks SET status = 'approved', updated_at = ? WHERE id = ? AND status = 'prep'",
            (_now(), task_id),
        )
        changed = cur.rowcount
    task = get_task(task_id)
    if task is None:
        raise TaskError("task not found", 404)
    if not changed:
        raise TaskError("approve is valid only when status is prep", 409)
    return task


# ---- dispatch and claim -------------------------------------------------

def is_eligible(task: dict) -> bool:
    """A task that a bot may take: approved, or new with triage now.

    It may come back after a usage-limit wait or a failed send, when its old job is over,
    its retry count is below MAX_SENDS, and `next_attempt_at` (if set) has passed.
    """
    if task["retry_count"] >= MAX_SENDS or task["dispatch_status"] in ("sent", "sending"):
        return False
    if task["job_id"] and task["dispatch_status"] not in ("waiting_limit", "failed"):
        return False
    due = parse_ts(task.get("next_attempt_at"))
    if due is not None and due > parse_ts(_now()):  # type: ignore[operator]
        return False
    return task["status"] == "approved" or (task["status"] == "new" and task["triage"] == "now")


def list_eligible(lane: str) -> list[dict]:
    return [t for t in list_tasks(lane)[::-1] if is_eligible(t)]  # oldest first


@contextmanager
def immediate():
    """One write transaction. Other writers wait."""
    conn = connect()
    conn.isolation_level = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")
    finally:
        conn.close()


def claim_task(task_id: str, bot: str, sending: bool = False) -> dict:
    """Take the one running slot of the lane. Return the task.

    The caller may take the same task again (confirm). A second task in the lane gets 409.
    """
    with immediate() as conn:
        r = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if r is None:
            raise TaskError("task not found", 404)
        task = _row(r)
        if bot != LANE_BOT[task["lane"]]:
            raise TaskError("bot does not match lane", 403)
        if task["status"] == "running":
            mine = task["claimed_by"] == bot or (task["claimed_by"] is None and task["dispatch_status"] == "sent")
            if mine and not sending:
                if task["claimed_by"] is None:
                    conn.execute("UPDATE tasks SET claimed_by = ?, updated_at = ? WHERE id = ?", (bot, _now(), task_id))
                    task["claimed_by"] = bot
                return task
            raise TaskError("task is already running", 409)
        if not is_eligible(task):
            raise TaskError("task is not eligible", 409)
        busy = conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE lane = ? AND status = 'running' AND id != ?", (task["lane"], task_id)
        ).fetchone()[0]
        if busy >= load_settings().max_concurrent:
            raise TaskError("bot already has a running task", 409)
        now = _now()
        if sending:
            conn.execute(
                "UPDATE tasks SET status = 'running', claimed_by = ?, dispatch_status = 'sending',"
                " dispatched_at = ?, updated_at = ?, resume_status = ?, job_id = NULL, next_attempt_at = NULL"
                " WHERE id = ?", (bot, now, now, task["status"], task_id))
        else:
            conn.execute(
                "UPDATE tasks SET status = 'running', claimed_by = ?, updated_at = ? WHERE id = ?",
                (bot, now, task_id))
    return get_task(task_id)  # type: ignore[return-value]


def set_sent_prompt(task_id: str, text: str) -> None:
    """Store the full prompt that goes to the hook. The `prompt` field stays as the owner wrote it."""
    with connect() as conn:
        conn.execute("UPDATE tasks SET sent_prompt = ? WHERE id = ?", (text, task_id))


def mark_sent(task_id: str, job_id: str | None) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE tasks SET dispatch_status = 'sent', job_id = ?, dispatch_note = NULL, updated_at = ?"
            " WHERE id = ? AND status = 'running'", (job_id, _now(), task_id))


def _restore_status(task: dict) -> str:
    """Status before the send. Old rows have no resume_status, so guess from triage."""
    if task["resume_status"] in ("new", "approved"):
        return task["resume_status"]
    return "new" if task["triage"] == "now" else "approved"


def _release(conn, task_id: str, note: str) -> None:
    """Free the slot after a failed job. Count it, wait with backoff, escalate after MAX_SENDS."""
    task = _row(conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone())
    count = task["retry_count"] + 1
    if count >= MAX_SENDS:
        status, next_at = "escalated", None
    else:
        status, next_at = _restore_status(task), ts_after(backoff_seconds(count))
    conn.execute(
        "UPDATE tasks SET status = ?, claimed_by = NULL, dispatch_status = 'failed', dispatch_note = ?,"
        " retry_count = ?, next_attempt_at = ?, updated_at = ? WHERE id = ?",
        (status, note[:500], count, next_at, _now(), task_id))


def release_failed_send(task_id: str, prev_status: str, note: str) -> dict:
    """The hook call failed. Free the slot. Count the failure. Escalate after MAX_SENDS."""
    with immediate() as conn:
        conn.execute("UPDATE tasks SET resume_status = ? WHERE id = ?", (prev_status, task_id))
        _release(conn, task_id, note)
    return get_task(task_id)  # type: ignore[return-value]


def list_pollable(lane: str = "personal") -> list[dict]:
    """Tasks that wait for a hook result, or whose send never finished."""
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT * FROM tasks WHERE lane = ? AND status NOT IN ('done', 'closed', 'archived')"
            " AND ((job_id IS NOT NULL AND job_id != '' AND (dispatch_status = 'sent' OR status = 'running'))"
            " OR (dispatch_status = 'sending' AND (job_id IS NULL OR job_id = '')))"
            " ORDER BY created_at, rowid", (lane,)).fetchall()
    finally:
        conn.close()
    return [_row(r) for r in rows]


def apply_poll(task_id: str, job_id: str | None, action: str, *, pr_url=None, note=None, next_at=None,
               stale_before: str | None = None) -> dict | None:
    """Write one poll result. Return the task, or None when the task changed and nothing was written.

    The check and the write share one transaction, so two ticks cannot apply one result twice.
    action: done | failed (end, no retry) | limit | retry (generic failure) | stale_send.
    """
    with immediate() as conn:
        r = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if r is None:
            return None
        task = _row(r)
        if task["status"] in ("done", "closed", "archived", "escalated", "failed"):
            return None
        if action == "stale_send":
            if not (task["dispatch_status"] == "sending" and not task["job_id"]
                    and stale_before and (task["dispatched_at"] or "") < stale_before):
                return None
        elif (task["job_id"] or None) != (job_id or None) or not (
                task["dispatch_status"] == "sent" or task["status"] == "running"):
            return None
        if action in ("done", "failed"):
            _write_result(conn, task_id, action, None, pr_url, note)
            conn.execute("UPDATE tasks SET next_attempt_at = NULL WHERE id = ?", (task_id,))
        elif action == "limit":
            conn.execute(
                "UPDATE tasks SET status = ?, claimed_by = NULL, dispatch_status = 'waiting_limit',"
                " dispatch_note = ?, next_attempt_at = ?, updated_at = ? WHERE id = ?",
                (_restore_status(task), (note or "usage limit")[:500], next_at, _now(), task_id))
        else:  # retry, stale_send
            _release(conn, task_id, note or "hook job failed")
    return get_task(task_id)


def set_dispatch(task_id: str, dispatch_status: str, note: str | None) -> None:
    """Record a dispatch state that does not change the task status (blocked, stubbed, shadow)."""
    with connect() as conn:
        conn.execute(
            "UPDATE tasks SET dispatch_status = ?, dispatch_note = ?, updated_at = ? WHERE id = ?"
            " AND status IN ('new', 'approved') AND (dispatch_status IS NOT ? OR dispatch_note IS NOT ?)",
            (dispatch_status, note, _now(), task_id, dispatch_status, note))


def _write_result(conn, task_id: str, result: str, job_id, pr_url, note) -> None:
    note = (note or "")[:500] or None
    conn.execute(
        "UPDATE tasks SET status = ?, job_id = COALESCE(?, job_id), pr_url = COALESCE(?, pr_url),"
        " result_note = ?, updated_at = ? WHERE id = ?", (result, job_id or None, pr_url or None, note, _now(), task_id))


def report_result(task_id: str, result: str, job_id=None, pr_url=None, note=None) -> dict:
    if result not in ("done", "failed"):
        raise TaskError("result must be done or failed", 400)
    for v in (job_id, pr_url, note):
        if v is not None and not isinstance(v, str):
            raise TaskError("job_id, pr_url, and note must be text", 400)
    with immediate() as conn:
        r = conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if r is None:
            raise TaskError("task not found", 404)
        if r[0] in ("done", "closed", "archived"):
            raise TaskError("task is already finished", 409)
        _write_result(conn, task_id, result, job_id, pr_url, note)
    return get_task(task_id)  # type: ignore[return-value]


def latest_personal_job_id() -> str | None:
    """Job id of the most recently updated personal task that has one (any status)."""
    conn = connect()
    try:
        r = conn.execute(
            "SELECT job_id FROM tasks WHERE lane = 'personal' AND job_id IS NOT NULL AND job_id != ''"
            " ORDER BY updated_at DESC, rowid DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    return r["job_id"] if r else None
