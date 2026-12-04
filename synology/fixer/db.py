"""SQLite access. The database file is {FIXER_DATA_DIR}/fixer.db."""

import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .config import DEFAULTS

LANES = ("personal", "company")
STATUSES = (
    "new", "held", "prep", "approved", "queued", "running",
    "done", "failed", "escalated", "closed", "archived",
)
TRIAGES = ("now", "later", "prep")
# A task in these statuses may still change status because of triage.
TRIAGE_OPEN = ("new", "held", "prep")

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


def _row(r: sqlite3.Row) -> dict:
    return {k: r[k] for k in ("id", "lane", "title", "body", "status", "triage", "created_at", "updated_at")}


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


def _status_after_triage(status: str, triage: str | None) -> str:
    if triage is None or status not in TRIAGE_OPEN:
        return status
    return {"later": "held", "prep": "prep", "now": "new"}[triage]


def create_task(lane: str, title, body=None, triage=None) -> dict:
    if lane not in LANES:
        raise TaskError("lane must be personal or company", 400)
    title, body, triage = norm_title(title), norm_body(body), norm_triage(triage)
    now = _now()
    task_id = uuid.uuid4().hex
    status = _status_after_triage("new", triage)
    with connect() as conn:
        conn.execute(
            "INSERT INTO tasks (id, lane, title, body, status, triage, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (task_id, lane, title, body or None, status, triage, now, now),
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
    """Edit title, body, triage. `fields` holds only keys the caller sent."""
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
    with connect() as conn:
        conn.execute(
            "UPDATE tasks SET title = ?, body = ?, triage = ?, status = ?, updated_at = ? WHERE id = ?",
            (title, body, triage, status, _now(), task_id),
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
