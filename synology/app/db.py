"""SQLite access. The database file is {FIXER_DATA_DIR}/fixer.db."""

import json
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
    "done", "failed", "escalated", "closed", "archived", "needs_answer",
)
TRIAGES = ("now", "later", "prep")
# Priority decides the ORDER of tasks that may start. Triage decides IF and WHEN. NULL reads as normal.
PRIORITIES = ("top", "normal", "low")
PRIORITY_RANK = {"top": 0, "normal": 1, "low": 2}
# A task in these statuses may still change status because of triage.
TRIAGE_OPEN = ("new", "held", "prep")

# Columns added after version 0.2.0. init_db adds them to an old database.
NEW_COLUMNS = (
    ("repo", "TEXT"), ("prompt", "TEXT"), ("job_id", "TEXT"), ("dispatch_status", "TEXT"),
    ("dispatched_at", "TEXT"), ("dispatch_note", "TEXT"), ("retry_count", "INTEGER NOT NULL DEFAULT 0"),
    ("claimed_by", "TEXT"), ("pr_url", "TEXT"), ("result_note", "TEXT"),
    ("next_attempt_at", "TEXT"), ("resume_status", "TEXT"),
    ("due", "TEXT"), ("timeout_min", "INTEGER"), ("base", "TEXT"), ("sent_prompt", "TEXT"),
    ("job_branch", "TEXT"), ("job_result", "TEXT"), ("extra_repos", "TEXT"), ("extra_prs", "TEXT"),
    ("priority", "TEXT"), ("finished_at", "TEXT"), ("fix_pr", "TEXT"),
    ("owner_only", "INTEGER NOT NULL DEFAULT 0"),
)
MAX_EXTRA_REPOS = 4  # the runner takes at most 4 repositories besides the main one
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


def _open(path) -> sqlite3.Connection:
    """The one place that opens a SQLite connection: WAL and a 5 s busy wait on every connection.
    A :memory: database cannot use WAL (journal_mode stays "memory"); that is fine."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    """Create the directory and apply the schema."""
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = _open(path)
    try:
        conn.executescript(_SCHEMA.read_text(encoding="utf-8"))
        have = {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}
        for name, decl in NEW_COLUMNS:
            if name not in have:
                conn.execute(f"ALTER TABLE tasks ADD COLUMN {name} {decl}")
        conn.commit()
        _rebuild_tasks_if_old(conn)
        _rebuild_questions_if_old(conn)
        _ensure_finished_at(conn)
        qcols = {r[1] for r in conn.execute("PRAGMA table_info(questions)")}
        for col in ("route_to", "hermes_sent_at", "muse_sent_at", "followup_task_id"):
            if col not in qcols:
                conn.execute(f"ALTER TABLE questions ADD COLUMN {col} TEXT")
        lecols = {r[1] for r in conn.execute("PRAGMA table_info(lucy_events)")}
        for col in ("first_to", "muse_sent_at", "escalated_at", "escalated_by", "escalate_note"):  # Miu-first routing
            if col not in lecols:
                conn.execute(f"ALTER TABLE lucy_events ADD COLUMN {col} TEXT")
        if "source_task_id" not in {r[1] for r in conn.execute("PRAGMA table_info(owner_questions)")}:
            conn.execute("ALTER TABLE owner_questions ADD COLUMN source_task_id TEXT")
        if "tags" not in {r[1] for r in conn.execute("PRAGMA table_info(events)")}:
            conn.execute("ALTER TABLE events ADD COLUMN tags TEXT")  # added in PR #95
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_tags ON events (tags)")  # here: an old table has no tags column before the ALTER
        if "event_id" not in {r[1] for r in conn.execute("PRAGMA table_info(agent_usage)")}:
            conn.execute("ALTER TABLE agent_usage ADD COLUMN event_id INTEGER")  # sample parsed from a 문서함 event
        if "reset_at" not in {r[1] for r in conn.execute("PRAGMA table_info(agent_usage)")}:
            conn.execute("ALTER TABLE agent_usage ADD COLUMN reset_at INTEGER")  # unix time of the weekly reset she reported
        for table, cols in (("oauth_codes", ("agent", "role", "lanes")),
                            ("oauth_tokens", ("agent", "role", "lanes", "refresh_hash", "refresh_expires_at"))):
            have_cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}  # added with OAuth agents
            for col in cols:
                if col not in have_cols:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} TEXT")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_oauth_refresh ON oauth_tokens (refresh_hash)"
                     " WHERE refresh_hash IS NOT NULL")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_usage_event ON agent_usage (event_id)"
                     " WHERE event_id IS NOT NULL")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_owner_questions_source ON owner_questions (source_task_id)"
                     " WHERE source_task_id IS NOT NULL")
        conn.commit()
        migrate_agent_names(conn)
        from . import events  # late import: events imports db

        events.backfill_usage(conn)
    finally:
        conn.close()
    _ready.add(str(path))


# finished_at = the time a task became done or closed. A trigger sets it on every status change,
# so each code path (UI, MCP, job end, automerge) is covered. It uses the new updated_at when that
# changed in the same statement (tests can move time), else the clock of SQLite.
_FINISHED_TRIGGERS = (
    "DROP TRIGGER IF EXISTS trg_tasks_finished_ins",
    "DROP TRIGGER IF EXISTS trg_tasks_finished_upd",
    "CREATE TRIGGER trg_tasks_finished_ins AFTER INSERT ON tasks"
    " WHEN NEW.status IN ('done', 'closed') AND NEW.finished_at IS NULL"
    " BEGIN UPDATE tasks SET finished_at = NEW.updated_at WHERE id = NEW.id; END",
    "CREATE TRIGGER trg_tasks_finished_upd AFTER UPDATE OF status ON tasks"
    " WHEN NEW.status IS NOT OLD.status"
    " BEGIN UPDATE tasks SET finished_at = CASE WHEN NEW.status IN ('done', 'closed') THEN"
    " (CASE WHEN NEW.updated_at IS NOT OLD.updated_at THEN NEW.updated_at"
    " ELSE strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now') END) ELSE NULL END WHERE id = NEW.id; END",
)


def _ensure_finished_at(conn: sqlite3.Connection) -> None:
    """Add the triggers and fill finished_at of old done/closed rows from updated_at. Idempotent."""
    for sql in _FINISHED_TRIGGERS:
        conn.execute(sql)
    conn.execute("UPDATE tasks SET finished_at = updated_at"
                 " WHERE status IN ('done', 'closed') AND finished_at IS NULL")
    conn.commit()


# One-time renames of agent ids (2026-12-11, owner). Run on every start; once done they change nothing.
AGENT_RENAMES = {"claudia": "lara", "클라우디아": "lara", "kusanagi": "motoko", "쿠사나기": "motoko",
                 "codex": "v", "코덱스": "v", "valerie": "v"}
_AGENT_COLUMNS = (("questions", "agent"), ("events", "actor"), ("task_revisions", "actor"), ("tasks", "claimed_by"),
                  ("lucy_events", "claimed_by"), ("agent_usage", "agent"))


def migrate_agent_names(conn: sqlite3.Connection | None = None) -> int:
    """Change stored old agent names to the current id (case-insensitive). Return how many values changed.

    agent_seen has one row per agent: the old row is merged into the new one with the newest seen_at.
    Other tables keep every row, so no count is lost."""
    own = conn is None
    conn = conn or connect()
    changed = 0
    try:
        for old, new in AGENT_RENAMES.items():
            for row in conn.execute("SELECT agent, seen_at FROM agent_seen WHERE lower(agent) = ?", (old,)).fetchall():
                conn.execute("DELETE FROM agent_seen WHERE agent = ?", (row[0],))
                conn.execute("INSERT INTO agent_seen (agent, seen_at) VALUES (?, ?) ON CONFLICT(agent) DO UPDATE SET"
                             " seen_at = MAX(seen_at, excluded.seen_at)", (new, row[1]))
                changed += 1
            for table, col in _AGENT_COLUMNS:
                have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
                if col in have:
                    changed += conn.execute(f"UPDATE {table} SET {col} = ? WHERE lower({col}) = ?", (new, old)).rowcount
        conn.commit()
    finally:
        if own:
            conn.close()
    return changed


# One-off move of personal "[확인]" tasks into owner_questions (approved by the owner on 2026-12-06).
CONFIRM_PREFIX = "[확인]"
CONFIRM_KEEP = ("edff030628c841a096330af1c7145575",)


def migrate_confirm_tasks(conn: sqlite3.Connection | None = None) -> dict:
    """Move personal-lane tasks titled "[확인]..." into owner_questions, then delete them. Idempotent.

    open task -> status 'open'; done/archived -> 'answered' (archive tab) with an empty answer.
    Insert, dependent cleanup and delete run in one transaction. A task id that already has a row
    (source_task_id) is skipped. CONFIRM_KEEP is never touched.
    """
    own = conn is None
    if own:
        conn = _open(db_path())
    conn.row_factory = sqlite3.Row
    opened = closed = 0
    try:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        try:
            marks = ",".join("?" for _ in CONFIRM_KEEP)
            rows = conn.execute(
                "SELECT * FROM tasks WHERE lane = 'personal' AND substr(title, 1, ?) = ?"
                f" AND id NOT IN ({marks})", (len(CONFIRM_PREFIX), CONFIRM_PREFIX, *CONFIRM_KEEP)).fetchall()
            for t in rows:
                tid = t["id"]
                if conn.execute("SELECT 1 FROM owner_questions WHERE source_task_id = ?", (tid,)).fetchone() is None:
                    done = t["status"] in ("done", "archived")
                    conn.execute(
                        "INSERT INTO owner_questions (id, task_id, repo, pr, title, body, created_at, status,"
                        " source_task_id) VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?)",
                        (uuid.uuid4().hex, t["repo"], t["pr_url"], t["title"], t["body"], t["created_at"],
                         "answered" if done else "open", tid))
                    closed += done
                    opened += not done
                # the task goes away, so rows that point to it must not dangle
                conn.execute("UPDATE owner_questions SET task_id = NULL WHERE task_id = ?", (tid,))
                for table in ("questions", "attachments", "opinions", "queue"):
                    conn.execute(f"DELETE FROM {table} WHERE task_id = ?", (tid,))
                conn.execute("DELETE FROM tasks WHERE id = ?", (tid,))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        if own:
            conn.close()
    return {"opened": opened, "closed": closed, "total": opened + closed}


def migrate_archived_to_closed(conn: sqlite3.Connection | None = None) -> int:
    """Set status 'closed' on every 'archived' task in both lanes. Idempotent: a second run changes 0 rows.

    Only status and updated_at change. CONFIRM_KEEP is never touched. One transaction.
    """
    own = conn is None
    if own:
        conn = _open(db_path())
    try:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        try:
            marks = ",".join("?" for _ in CONFIRM_KEEP)
            cur = conn.execute(
                "UPDATE tasks SET status = 'closed', updated_at = ? WHERE status = 'archived'"
                f" AND id NOT IN ({marks})", (_now(), *CONFIRM_KEEP))
            n = cur.rowcount
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        if own:
            conn.close()
    return n


migrate_personal_archived_to_closed = migrate_archived_to_closed  # old name


def run_startup_migrations() -> dict:
    """Run after init_db at app start. Writes one 문서함 record only when something moved."""
    res = migrate_confirm_tasks()
    moved = migrate_archived_to_closed()
    marked = migrate_owner_tasks()
    if moved:
        from . import events

        events.record("other", "info", actor="system", notify=False,
                      note=f"보관 작업 {moved}건(개인·회사 레인)을 '종료'(완료·종료)로 옮김")
    if marked:
        from . import events

        events.record("other", "info", actor="system", notify=False,
                      note=f"'[주인 할 일]' 작업 {marked}건에 '주인 결정' 표시를 붙임")
    if res["total"]:
        from . import events

        events.record("other", "info", actor="system", notify=False,
                      note=f"[확인] 작업 {res['total']}건을 '용용이 답할 질문'으로 옮김"
                           f" (열린 {res['opened']}건, 보관 {res['closed']}건)")
    return res


def _rebuild_tasks_if_old(conn: sqlite3.Connection) -> None:
    """An old tasks table has a status CHECK without `needs_answer`. Rebuild it and keep every row.

    SQLite cannot change a CHECK in place. This is the documented copy, drop, rename sequence.
    """
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'tasks'").fetchone()
    if row is None or "needs_answer" in (row[0] or ""):
        return
    m = re.search(r"CREATE TABLE IF NOT EXISTS tasks \(.*?\n\);", _SCHEMA.read_text(encoding="utf-8"), re.S)
    if m is None:
        raise RuntimeError("tasks schema not found")
    ddl = m.group(0).replace("IF NOT EXISTS tasks", "tasks_new", 1)
    new_cols = [r[1] for r in conn.execute("PRAGMA table_info(tasks)")]
    conn.isolation_level = None
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DROP TABLE IF EXISTS tasks_new")
        conn.execute(ddl)
        want = {r[1] for r in conn.execute("PRAGMA table_info(tasks_new)")}
        cols = ", ".join(c for c in new_cols if c in want)
        conn.execute(f"INSERT INTO tasks_new ({cols}) SELECT {cols} FROM tasks")
        conn.execute("DROP TABLE tasks")
        conn.execute("ALTER TABLE tasks_new RENAME TO tasks")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_lane_status ON tasks (lane, status)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_source_key ON tasks (source_key)"
                     " WHERE source_key IS NOT NULL")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _rebuild_table(conn: sqlite3.Connection, name: str, backfill: str | None = None) -> None:
    """Copy, drop, rename for one table of schema.sql. Keep every row. Then apply the schema again (indexes)."""
    m = re.search(rf"CREATE TABLE IF NOT EXISTS {name} \(.*?\n\);", _SCHEMA.read_text(encoding="utf-8"), re.S)
    if m is None:
        raise RuntimeError(f"{name} schema not found")
    ddl = m.group(0).replace(f"IF NOT EXISTS {name}", f"{name}_new", 1)
    old_cols = [r[1] for r in conn.execute(f"PRAGMA table_info({name})")]
    conn.isolation_level = None
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(f"DROP TABLE IF EXISTS {name}_new")
        conn.execute(ddl)
        want = {r[1] for r in conn.execute(f"PRAGMA table_info({name}_new)")}
        cols = ", ".join(c for c in old_cols if c in want)
        conn.execute(f"INSERT INTO {name}_new ({cols}) SELECT {cols} FROM {name}")
        conn.execute(f"DROP TABLE {name}")
        conn.execute(f"ALTER TABLE {name}_new RENAME TO {name}")
        if backfill:
            conn.execute(backfill)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.executescript(_SCHEMA.read_text(encoding="utf-8"))


def _rebuild_questions_if_old(conn: sqlite3.Connection) -> None:
    """Old `questions` needs task_id (NOT NULL) and has no agent/lane. Old `owner_questions` has no `withdrawn`."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(questions)")}
    if "agent" not in cols:
        _rebuild_table(
            conn, "questions",
            "UPDATE questions SET agent = 'lara', lane = (SELECT lane FROM tasks WHERE tasks.id = questions.task_id),"
            " repo = (SELECT repo FROM tasks WHERE tasks.id = questions.task_id)")
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'owner_questions'").fetchone()
    if row is not None and "withdrawn" not in (row[0] or ""):
        _rebuild_table(conn, "owner_questions")


def connect() -> sqlite3.Connection:
    if str(db_path()) not in _ready or not db_path().exists():
        init_db()
    conn = _open(db_path())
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
            "timeout_min", "base", "sent_prompt", "job_branch", "job_result", "extra_repos", "finished_at", "fix_pr")
    have = set(r.keys())  # light list selects leave the long columns out
    out = {k: (r[k] if k in have else None) for k in keys}
    out["owner_only"] = bool(r["owner_only"])
    out["priority"] = r["priority"] if r["priority"] in PRIORITY_RANK else "normal"  # NULL = normal
    try:
        out["extra_prs"] = json.loads(r["extra_prs"]) if "extra_prs" in have and r["extra_prs"] else []
    except ValueError:
        out["extra_prs"] = []
    return out


def extra_repo_list(task: dict) -> list[str]:
    return [r for r in (task.get("extra_repos") or "").split(",") if r]


def norm_triage(value) -> str | None:
    if value in (None, ""):
        return None
    if value not in TRIAGES:
        raise TaskError("triage must be empty, now, later, or prep", 400)
    return value


def norm_priority(value) -> str:
    """Empty or missing means normal. An unknown value is a 400 error."""
    if value in (None, ""):
        return "normal"
    if value not in PRIORITY_RANK:
        raise TaskError("priority must be empty, top, normal, or low", 400)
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


def norm_extra_repos(value, repo: str | None) -> str | None:
    """Repositories changed together with `repo` in one job. A list or a comma/space separated text.
    Stored as "owner/a,owner/b". The main repo and repeats are dropped."""
    if value in (None, "", []):
        return None
    if isinstance(value, str):
        value = value.replace(",", " ").split()
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise TaskError("extra_repos must be a list of owner/name", 400)
    found = [r for r in dict.fromkeys(norm_repo(v) for v in value) if r and r != repo]
    if found and not repo:
        raise TaskError("extra_repos needs a repo", 400)
    if len(found) > MAX_EXTRA_REPOS:
        raise TaskError(f"at most {MAX_EXTRA_REPOS} extra_repos", 400)
    return ",".join(found) or None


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


def norm_fix_pr(value) -> str | None:
    """The PR this task fixes: a number (139, "#139") or a GitHub PR URL. Empty means none."""
    from . import github

    if value is None or value == "":
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        raise TaskError("fix_pr must be a PR number or URL", 400)
    value = value.strip().lstrip("#")
    if not value:
        return None
    if value.isdigit() and int(value) > 0:
        return str(int(value))
    if github.parse_pr_url(value):
        return value
    raise TaskError("fix_pr must be a PR number or a GitHub PR URL", 400)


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


def norm_owner_only(value) -> bool:
    """The owner-only mark. Only a real boolean (or 0/1) is accepted, so "false" text cannot turn it on."""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    raise TaskError("owner_only must be true or false", 400)


def create_task(lane: str, title, body=None, triage=None, repo=None, prompt=None, timeout_min=None,
                base=None, extra_repos=None, priority=None, fix_pr=None, owner_only=None) -> dict:
    if lane not in LANES:
        raise TaskError("lane must be personal or company", 400)
    title, body, triage = norm_title(title), norm_body(body), norm_triage(triage)
    repo, prompt = norm_repo(repo), norm_prompt(prompt)
    extra_repos = norm_extra_repos(extra_repos, repo)
    timeout_min, base = norm_timeout(timeout_min), norm_base(base)
    priority = norm_priority(priority)
    fix_pr = norm_fix_pr(fix_pr)
    owner_only = norm_owner_only(owner_only)
    now = _now()
    task_id = uuid.uuid4().hex
    status = _status_after_triage("new", triage)
    with connect() as conn:
        conn.execute(
            "INSERT INTO tasks (id, lane, title, body, status, triage, created_at, updated_at, repo, prompt,"
            " timeout_min, base, extra_repos, priority, fix_pr, owner_only) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (task_id, lane, title, body or None, status, triage, now, now, repo, prompt, timeout_min, base,
             extra_repos, priority, fix_pr, int(owner_only)),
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


def task_repos(lane: str) -> list[str]:
    """Distinct main repos of one lane. Reads one short column, not whole rows."""
    conn = connect()
    try:
        rows = conn.execute("SELECT DISTINCT repo FROM tasks WHERE lane = ? AND repo IS NOT NULL AND repo != ''", (lane,)).fetchall()
    finally:
        conn.close()
    return [r[0] for r in rows]


# An owner-only task that still waits for the owner. Done, closed and archived ones go to the finished lists.
OWNER_OPEN_SQL = "(owner_only = 1 AND status NOT IN ('done', 'closed', 'archived', 'running', 'queued'))"
_PRIORITY_ORDER_SQL = "CASE COALESCE(priority, 'normal') WHEN 'top' THEN 0 WHEN 'low' THEN 2 ELSE 1 END"


# Columns a list card reads. The long ones (prompt, sent_prompt, body, job_result, result_note, extra_prs) stay out.
_LIGHT_COLS = ("id, lane, title, status, triage, created_at, updated_at, repo, job_id, dispatch_status, dispatched_at,"
               " dispatch_note, retry_count, claimed_by, pr_url, next_attempt_at, resume_status, source_key, due,"
               " timeout_min, base, job_branch, extra_repos, finished_at, fix_pr, owner_only, priority")


_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def page_tasks(lane: str | None, statuses: tuple[str, ...] | None, exclude: tuple[str, ...] = (), triage: str = "",
               page=1, priority: str = "", sort: str = "", owner: str = "", light: bool = False,
               q: str = "", repo: str = "") -> tuple[list[dict], dict]:
    """One page of a lane list (lane None = both lanes), newest first. `statuses` keeps only those; `exclude` drops those.
    `triage` is "" (all), "none" (no triage), or a triage value.
    `priority` is "" (all) or top, normal, low (NULL counts as normal). `sort` "priority" puts top first, then newest first.
    `owner` is "" (no filter), "only" (open owner-only tasks, the 주인 결정 tab) or "exclude" (everything else).
    `light` skips the long columns (their keys are None) for list pages.
    `q` (max 100 chars) matches title, repo or id prefix, case-insensitive, % and _ literal. `repo` (owner/name) matches
    the main repo or one of extra_repos exactly. Both run in SQL.
    Filter and sort run in SQL before the page is cut. Return (rows, page info)."""
    from . import paging

    if lane is not None and lane not in LANES:  # None = both lanes merged
        raise TaskError("lane must be personal or company", 400)
    where, args = (["lane = ?"], [lane]) if lane else (["1 = 1"], [])
    if statuses is not None:
        where.append("status IN (%s)" % ",".join("?" * len(statuses)))
        args += list(statuses)
    if exclude:
        where.append("status NOT IN (%s)" % ",".join("?" * len(exclude)))
        args += list(exclude)
    if owner == "only":
        where.append(OWNER_OPEN_SQL)
    elif owner == "exclude":
        where.append(f"NOT ({OWNER_OPEN_SQL})")
    if triage == "none":
        where.append("(triage IS NULL OR triage = '')")
    elif triage:
        where.append("triage = ?")
        args.append(triage)
    if priority:
        if priority not in PRIORITY_RANK:
            raise TaskError("priority must be top, normal, or low", 400)
        where.append("COALESCE(priority, 'normal') = ?")
        args.append(priority)
    q = (q or "").strip()[:100]
    if q:
        like = "%" + q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        parts = ["LOWER(title) LIKE ? ESCAPE '\\'", "LOWER(COALESCE(repo, '')) LIKE ? ESCAPE '\\'"]
        args += [like, like]
        if len(q) >= 8:  # id prefix: first 8+ characters of the id
            parts.append("LOWER(id) LIKE ? ESCAPE '\\'")
            args.append(like[1:])
        where.append("(" + " OR ".join(parts) + ")")
    repo = (repo or "").strip()
    if _REPO_RE.match(repo):
        where.append("(repo = ? OR instr(',' || COALESCE(extra_repos, '') || ',', ?) > 0)")
        args += [repo, f",{repo},"]
    order = "created_at DESC, rowid DESC"
    if statuses is not None and set(statuses) <= {"done", "closed"}:  # finished lists: newest finish first
        order = "COALESCE(finished_at, updated_at) DESC, created_at DESC, rowid DESC"
    if sort == "priority":
        order = f"{_PRIORITY_ORDER_SQL}, {order}"
    cond = " AND ".join(where)
    conn = connect()
    try:
        total = conn.execute(f"SELECT COUNT(*) FROM tasks WHERE {cond}", args).fetchone()[0]
        pg, pages, offset = paging.clamp(page, total)
        rows = conn.execute(f"SELECT {_LIGHT_COLS if light else '*'} FROM tasks WHERE {cond} ORDER BY {order} LIMIT ? OFFSET ?",
                            (*args, paging.PAGE_SIZE, offset)).fetchall()
    finally:
        conn.close()
    return [_row(r) for r in rows], {"page": pg, "pages": pages, "total": total}


REVISION_FIELDS = ("title", "body", "prompt", "repo", "extra_repos", "triage", "priority")


def note_header(actor: str, now: datetime | None = None) -> str:
    """`[<actor> YYYY-MM-DD HH:MM KST]` for an appended note."""
    from zoneinfo import ZoneInfo
    t = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("Asia/Seoul"))
    return f"[{actor} {t:%Y-%m-%d %H:%M} KST]"


def append_to_body(body: str | None, note: str, actor: str) -> str:
    block = f"{note_header(actor)}\n{note.strip()}"
    return f"{body.rstrip()}\n\n{block}" if body and body.strip() else block


def list_revisions(task_id: str, page=1) -> tuple[list[dict], dict]:
    from . import paging
    conn = connect()
    try:
        total = conn.execute("SELECT COUNT(*) FROM task_revisions WHERE task_id = ?", (task_id,)).fetchone()[0]
        pg, pages, offset = paging.clamp(page, total)
        rows = conn.execute("SELECT field, old_value, new_value, actor, created_at FROM task_revisions"
                            " WHERE task_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
                            (task_id, paging.PAGE_SIZE, offset)).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows], {"page": pg, "pages": pages, "total": total}


def list_revisions_range(task_id: str, limit: int = 100, offset: int = 0) -> dict:
    conn = connect()
    try:
        total = conn.execute("SELECT COUNT(*) FROM task_revisions WHERE task_id = ?", (task_id,)).fetchone()[0]
        rows = conn.execute("SELECT field, old_value, new_value, actor, created_at FROM task_revisions"
                            " WHERE task_id = ? ORDER BY id DESC LIMIT ? OFFSET ?", (task_id, limit, offset)).fetchall()
    finally:
        conn.close()
    return {"revisions": [dict(r) for r in rows], "total": total}


def _next_stamp(old: str | None) -> str:
    """Now, but always later than `old`, so two saves in one second still change updated_at."""
    now = _now()
    prev = parse_ts(old)
    if prev is not None and now <= prev.isoformat(timespec="seconds"):
        return (prev + timedelta(seconds=1)).isoformat(timespec="seconds")
    return now


def update_task(task_id: str, fields: dict, actor: str = "owner", append_note: str | None = None,
                expected_updated_at: str | None = None) -> dict:
    """Edit title, body, triage, repo, prompt. `fields` holds only keys the caller sent.

    append_note adds a headed paragraph to the end of the body. Every change of a revision field
    writes one task_revisions row. expected_updated_at (optional) is the updated_at the caller saw:
    if the stored value differs, nothing is written and TaskError 409 is raised. The read, the
    check and the write run in one write transaction.
    """
    with immediate() as conn:
        _update_task(conn, task_id, fields, actor, append_note, expected_updated_at)
    return get_task(task_id)  # type: ignore[return-value]


def _update_task(conn, task_id: str, fields: dict, actor: str, append_note: str | None,
                 expected_updated_at: str | None) -> None:
    task = get_task(task_id)
    if task is None:
        raise TaskError("task not found", 404)
    if expected_updated_at is not None and (task["updated_at"] or "") != expected_updated_at:
        raise TaskError("task changed since the form was opened", 409)
    title, body, triage, status = task["title"], task["body"], task["triage"], task["status"]
    if "title" in fields:
        title = norm_title(fields["title"])
    if "body" in fields:
        body = norm_body(fields["body"]) or None
    if append_note is not None:
        if not isinstance(append_note, str) or not append_note.strip():
            raise TaskError("append_note must be non-empty text", 400)
        body = append_to_body(body, append_note, actor)
    if "triage" in fields:
        triage = norm_triage(fields["triage"])
        status = _status_after_triage(status, triage)
    priority = task["priority"]
    if "priority" in fields:
        priority = norm_priority(fields["priority"])
    repo, prompt = task["repo"], task["prompt"]
    if "repo" in fields:
        repo = norm_repo(fields["repo"])
    if "prompt" in fields:
        prompt = norm_prompt(fields["prompt"])
    extra_repos = task["extra_repos"]
    if "extra_repos" in fields or "repo" in fields:
        extra_repos = norm_extra_repos(fields.get("extra_repos", extra_repos), repo)
    timeout_min, base = task["timeout_min"], task["base"]
    if "timeout_min" in fields:
        timeout_min = norm_timeout(fields["timeout_min"])
    if "base" in fields:
        base = norm_base(fields["base"])
    fix_pr = task["fix_pr"]
    if "fix_pr" in fields:
        fix_pr = norm_fix_pr(fields["fix_pr"])
    owner_only = task["owner_only"]
    if "owner_only" in fields:
        owner_only = norm_owner_only(fields["owner_only"])
    # A changed spec input makes an old sent_prompt stale: drop it so the next send builds a new one.
    stale = (title, body, repo, extra_repos, prompt, base) != (
        task["title"], task["body"], task["repo"], task["extra_repos"], task["prompt"], task["base"])
    now = _next_stamp(task["updated_at"])
    conn.execute(
        "UPDATE tasks SET title = ?, body = ?, triage = ?, status = ?, repo = ?, prompt = ?,"
        " timeout_min = ?, base = ?, extra_repos = ?, priority = ?, fix_pr = ?, owner_only = ?, sent_prompt = CASE WHEN ? THEN NULL ELSE sent_prompt END,"
        " updated_at = ? WHERE id = ?",
        (title, body, triage, status, repo, prompt, timeout_min, base, extra_repos, priority, fix_pr, int(owner_only), stale, now, task_id),
    )
    new = {"title": title, "body": body, "prompt": prompt, "repo": repo, "triage": triage,
           "extra_repos": extra_repos, "priority": priority}
    for f in REVISION_FIELDS:
        if (task[f] or None) != (new[f] or None):
            conn.execute("INSERT INTO task_revisions (task_id, field, old_value, new_value, actor, created_at)"
                         " VALUES (?, ?, ?, ?, ?, ?)", (task_id, f, task[f], new[f], actor, now))


CLOSE_TARGETS = ("done", "closed", "new")


def set_task_status(task_id: str, target: str) -> tuple[dict, str]:
    """Close (done or closed) or reopen (new) a task. Return (task, previous status).

    done/closed: allowed from any other status. A running job is not stopped.
    new: allowed only from done or closed. It clears the dispatch state so the dispatcher may try again.
    """
    if target not in CLOSE_TARGETS:
        raise TaskError("status must be done, closed or new", 400)
    with immediate() as conn:
        r = conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if r is None:
            raise TaskError("task not found", 404)
        before = r["status"]
        if target == "new":
            if before not in ("done", "closed"):
                raise TaskError("reopen is valid only when status is done or closed", 409)
            conn.execute(
                "UPDATE tasks SET status = 'new', dispatch_status = NULL, retry_count = 0, next_attempt_at = NULL,"
                " job_id = NULL, claimed_by = NULL, updated_at = ? WHERE id = ?", (_now(), task_id))
        else:
            if before in ("done", "closed"):
                raise TaskError("task is already done or closed", 409)
            conn.execute("UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?", (target, _now(), task_id))
    return get_task(task_id), before  # type: ignore[return-value]


RESEND_BLOCKED = ("running", "queued", "done", "closed")


def can_resend(task: dict) -> bool:
    """Send again is for a task whose dispatch gave up: escalated or failed, or dispatch_status failed."""
    if task["status"] in RESEND_BLOCKED:
        return False
    return task["status"] in ("escalated", "failed") or task["dispatch_status"] == "failed"


def resend_task(task_id: str) -> tuple[dict, str]:
    """Reset the dispatch state so the dispatcher sends the task again. Return (task, previous status).

    Status goes to `new` and an empty triage becomes `now`, so the task is eligible again.
    Title, body, prompt, repo, base, timeout and attachments stay. The hook is not called here.
    """
    with immediate() as conn:
        r = conn.execute("SELECT status, dispatch_status, triage FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if r is None:
            raise TaskError("task not found", 404)
        if not can_resend(dict(r)):
            raise TaskError("send again is valid only for escalated or failed tasks "
                            "(not running, queued, done or closed)", 409)
        conn.execute(
            "UPDATE tasks SET status = 'new', triage = COALESCE(NULLIF(triage, ''), 'now'), dispatch_status = NULL,"
            " retry_count = 0, next_attempt_at = NULL, dispatch_note = NULL, job_id = NULL, claimed_by = NULL,"
            " updated_at = ? WHERE id = ?", (_now(), task_id))
    return get_task(task_id), r["status"]  # type: ignore[return-value]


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
    waiting_repo is set only by the dispatch pass on a task that was already eligible (its old job over),
    so it stays eligible: otherwise a resent task that waits for the repo lock would never be checked again.
    """
    if task.get("owner_only"):  # only the owner can do it: never send it to a coding agent
        return False
    if task["retry_count"] >= MAX_SENDS or task["dispatch_status"] in ("sent", "sending"):
        return False
    if task["job_id"] and task["dispatch_status"] not in ("waiting_limit", "failed", "waiting_repo"):
        return False
    due = parse_ts(task.get("next_attempt_at"))
    if due is not None and due > parse_ts(_now()):  # type: ignore[operator]
        return False
    return task["status"] == "approved" or (task["status"] == "new" and task["triage"] == "now")


def list_eligible(lane: str) -> list[dict]:
    """Eligible tasks of one lane: priority rank first (top, normal, low), then oldest first.

    Every send path (first send, retry, usage-limit return, resend) reads this list.
    sorted() is stable, so equal priorities keep the oldest-first order.
    """
    oldest_first = [t for t in list_tasks(lane)[::-1] if is_eligible(t)]
    return sorted(oldest_first, key=lambda t: PRIORITY_RANK[t["priority"]])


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
    """Status after a failed send or a usage-limit wait. Never make an ineligible task eligible.

    `approved` only when the task was approved before the send. `new` only when triage is now.
    Otherwise a non-eligible status (`prep` for triage prep, else `held`).
    """
    prev = task["resume_status"]
    if prev == "approved":
        return "approved"
    if prev == "needs_answer":
        return "needs_answer"
    if task["triage"] == "now":
        return "new"
    return "prep" if task["triage"] == "prep" else "held"


def _open_count(conn, task_id: str) -> int:
    return conn.execute("SELECT COUNT(*) FROM questions WHERE task_id = ? AND status = 'open'",
                        (task_id,)).fetchone()[0]


def _release(conn, task_id: str, note: str, final: bool = False, free: bool = False) -> None:
    """Free the slot after a failed job. Count it, wait with backoff, escalate after MAX_SENDS.

    free: the runner restarted under the job (NAS shutdown). Not the task's fault: no count, no wait.
    """
    task = _row(conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone())
    count = task["retry_count"] + (0 if free else 1)
    if final:  # a permanent failure: retrying cannot help
        count = max(count, MAX_SENDS)
    if count >= MAX_SENDS:
        status, next_at = "escalated", None
    else:
        status, next_at = _restore_status(task), (None if free else ts_after(backoff_seconds(count)))
        if status == "needs_answer" and not _open_count(conn, task_id):
            status = "failed"  # a follow-up job failed and no open question is left to answer
    conn.execute(
        "UPDATE tasks SET status = ?, claimed_by = NULL, dispatch_status = 'failed', dispatch_note = ?,"
        " retry_count = ?, next_attempt_at = ?, updated_at = ? WHERE id = ?",
        (status, note[:500], count, next_at, _now(), task_id))


def release_failed_send(task_id: str, prev_status: str, note: str, final: bool = False) -> dict:
    """The hook call failed. Free the slot. Count the failure. Escalate after MAX_SENDS (at once when final)."""
    with immediate() as conn:
        conn.execute("UPDATE tasks SET resume_status = ? WHERE id = ?", (prev_status, task_id))
        _release(conn, task_id, note, final)
    return get_task(task_id)  # type: ignore[return-value]


def list_pollable(lane: str = "personal") -> list[dict]:
    """Tasks that wait for a hook result, or whose send never finished."""
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT * FROM tasks WHERE lane = ? AND status NOT IN ('done', 'closed', 'archived', 'needs_answer')"
            " AND ((job_id IS NOT NULL AND job_id != '' AND (dispatch_status = 'sent' OR status = 'running'))"
            " OR (dispatch_status = 'sending' AND (job_id IS NULL OR job_id = '')))"
            " ORDER BY created_at, rowid", (lane,)).fetchall()
    finally:
        conn.close()
    return [_row(r) for r in rows]


def apply_poll(task_id: str, job_id: str | None, action: str, *, pr_url=None, note=None, next_at=None,
               stale_before: str | None = None, branch: str | None = None, job_result: str | None = None,
               questions: list[str] | None = None) -> dict | None:
    """Write one poll result. Return the task, or None when the task changed and nothing was written.

    The check and the write share one transaction, so two ticks cannot apply one result twice.
    action: done | failed (end, no retry) | questions (end with open questions) | limit | retry | stale_send
    | interrupted (the runner restarted under the job: send again, not counted).
    """
    with immediate() as conn:
        r = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if r is None:
            return None
        task = _row(r)
        if task["status"] in ("done", "closed", "archived", "escalated", "failed", "needs_answer"):
            return None
        if action == "stale_send":
            if not (task["dispatch_status"] == "sending" and not task["job_id"]
                    and stale_before and (task["dispatched_at"] or "") < stale_before):
                return None
        elif (task["job_id"] or None) != (job_id or None) or not (
                task["dispatch_status"] == "sent" or task["status"] == "running"):
            return None
        if action in ("done", "failed", "questions"):
            for text in questions or []:
                conn.execute(
                    "INSERT INTO questions (id, task_id, job_id, pr_url, text, agent, lane, repo, created_at, status)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open')",
                    (uuid.uuid4().hex, task_id, job_id or None, pr_url or task["pr_url"], text,
                     LANE_BOT.get(task["lane"], "lara"), task["lane"], task["repo"], _now()))
            waiting = action == "questions" or _open_count(conn, task_id) > 0
            _write_result(conn, task_id, "needs_answer" if waiting else action, None, pr_url, note)
            conn.execute(
                "UPDATE tasks SET next_attempt_at = NULL, job_branch = COALESCE(?, job_branch),"
                " job_result = COALESCE(?, job_result), claimed_by = CASE WHEN ? THEN NULL ELSE claimed_by END"
                " WHERE id = ?", (branch, job_result or ("done" if action == "done" else "failed"), waiting, task_id))
        elif action == "limit":
            conn.execute(
                "UPDATE tasks SET status = ?, claimed_by = NULL, dispatch_status = 'waiting_limit',"
                " dispatch_note = ?, next_attempt_at = ?, updated_at = ? WHERE id = ?",
                (_restore_status(task) if not (task["resume_status"] == "needs_answer"
                                               and not _open_count(conn, task_id)) else "failed",
                 (note or "usage limit")[:500], next_at, _now(), task_id))
        else:  # retry, stale_send, interrupted
            _release(conn, task_id, note or "hook job failed", free=action == "interrupted")
    return get_task(task_id)


def set_extra_prs(task_id: str, job_id: str | None, prs: list[dict]) -> None:
    """Keep the PRs the runner opened in the extra repositories of one job: [{repo, pr_url, commit_sha}]."""
    clean = []
    for p in prs[:MAX_EXTRA_REPOS]:
        if isinstance(p, dict) and isinstance(p.get("repo"), str) and _REPO.match(p["repo"]):
            clean.append({k: p[k] for k in ("repo", "pr_url", "commit_sha") if isinstance(p.get(k), str)})
    if not clean:
        return
    with connect() as conn:
        conn.execute("UPDATE tasks SET extra_prs = ? WHERE id = ? AND job_id IS ?", (json.dumps(clean), task_id, job_id))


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


# ---- questions ------------------------------------------------------------

QUESTION_STATUSES = ("open", "answered", "escalated")
LIST_QUESTION_STATUSES = ("open", "answered", "escalated", "withdrawn")  # the MCP enum (withdrawn: owner questions only)
_QUESTION_KEYS = ("id", "task_id", "job_id", "pr_url", "text", "created_at", "status", "answer", "answered_at",
                  "follow_up_job_id", "route_to", "hermes_sent_at", "muse_sent_at", "followup_task_id")
AGENT_MAX, QUESTION_TITLE_MAX = 40, 1000


def _question(r: sqlite3.Row) -> dict:
    out = {k: r[k] for k in _QUESTION_KEYS}
    out.update(followup_lane=r["followup_lane"], followup_title=r["followup_title"])
    out.update(task_title=r["task_title"], lane=r["q_lane"], repo=r["q_repo"], task_status=r["task_status"],
               body=r["body"], agent=r["agent"] or "lara", pr=r["pr_url"])
    return out


_Q_SELECT = ("SELECT q.*, t.title AS task_title, COALESCE(q.lane, t.lane) AS q_lane,"
             " COALESCE(q.repo, t.repo) AS q_repo, t.status AS task_status,"
             " ft.lane AS followup_lane, ft.title AS followup_title"
             " FROM questions q LEFT JOIN tasks t ON t.id = q.task_id LEFT JOIN tasks ft ON ft.id = q.followup_task_id")


def list_questions(status: str | None = "open", lanes: tuple[str, ...] = LANES, route: str | None = None) -> list[dict]:
    """Questions of the given status (None = any), newest first, only for questions in `lanes`.
    route=None: questions for Lucy (never the ones routed to Kiwi). route="kiwi": only those routed to Kiwi."""
    if status is not None and status not in QUESTION_STATUSES:
        raise TaskError("status must be open, answered, or escalated for questions to Lucy", 400)
    conn = connect()
    try:
        rows = conn.execute(
            _Q_SELECT + " WHERE (? IS NULL OR q.status = ?)"
            + (" AND q.route_to = 'kiwi'" if route == "kiwi" else " AND COALESCE(q.route_to, '') != 'kiwi'")
            + " ORDER BY q.created_at DESC, q.rowid DESC", (status, status)).fetchall()
    finally:
        conn.close()
    return [_question(r) for r in rows if r["q_lane"] in lanes]


HERMES_ANSWERED = "q.status = 'answered' AND COALESCE(q.route_to, '') = 'hermes'"  # closed while the first responder (Hermes/LLM) still held it


LEVEL_SQL = {"lucy": " AND COALESCE(q.route_to, 'lucy') = 'lucy'", "hermes": " AND q.route_to = 'hermes'",
             "muse": " AND q.route_to = 'muse'", "kiwi": " AND q.route_to = 'kiwi'"}  # level filter of the open list; anything else = all levels


def _by_hermes(by_hermes: bool | None) -> str:
    """SQL filter: True = answered by Hermes, False = not answered by Hermes, None = no filter."""
    if by_hermes is None:
        return ""
    return f" AND {'' if by_hermes else 'NOT '}({HERMES_ANSWERED})"


def page_questions(statuses: tuple[str, ...], page=1, by_hermes: bool | None = None, level: str | None = None) -> tuple[list[dict], int]:
    """One page of questions (both lanes). Open: newest created first. Others: newest answer first.
    Return (rows, total). The page is clamped by the caller through `page_info`."""
    from . import paging

    marks = ",".join("?" * len(statuses))
    conn = connect()
    try:
        flt = _by_hermes(by_hermes) + LEVEL_SQL.get(level or "", "")
        total = conn.execute(f"SELECT COUNT(*) FROM questions q WHERE q.status IN ({marks}){flt}", statuses).fetchone()[0]
        _, _, offset = paging.clamp(page, total)
        rows = conn.execute(_Q_SELECT + f" WHERE q.status IN ({marks}){flt}"
                            " ORDER BY COALESCE(q.answered_at, q.created_at) DESC, q.rowid DESC LIMIT ? OFFSET ?",
                            (*statuses, paging.PAGE_SIZE, offset)).fetchall()
    finally:
        conn.close()
    return [_question(r) for r in rows], total


def count_questions(statuses: tuple[str, ...], by_hermes: bool | None = None, level: str | None = None) -> int:
    marks = ",".join("?" * len(statuses))
    conn = connect()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM questions q WHERE q.status IN ({marks}){_by_hermes(by_hermes)}{LEVEL_SQL.get(level or '', '')}",
                            statuses).fetchone()[0]
    finally:
        conn.close()


def count_owner_questions(statuses: tuple[str, ...]) -> int:
    marks = ",".join("?" * len(statuses))
    conn = connect()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM owner_questions WHERE status IN ({marks})", statuses).fetchone()[0]
    finally:
        conn.close()


def page_owner_questions(statuses: tuple[str, ...], page=1) -> tuple[list[dict], int]:
    from . import paging

    marks = ",".join("?" * len(statuses))
    conn = connect()
    try:
        total = conn.execute(f"SELECT COUNT(*) FROM owner_questions WHERE status IN ({marks})", statuses).fetchone()[0]
        _, _, offset = paging.clamp(page, total)
        rows = conn.execute(_OQ_SELECT + f" WHERE q.status IN ({marks})"
                            " ORDER BY COALESCE(q.withdrawn_at, q.answered_at, q.created_at) DESC, q.rowid DESC"
                            " LIMIT ? OFFSET ?", (*statuses, paging.PAGE_SIZE, offset)).fetchall()
    finally:
        conn.close()
    return [_owner_q(r) for r in rows], total


def create_lucy_question(lane: str, agent: str, title: str, body: str | None, task_id: str | None,
                         repo: str | None, pr: str | None) -> dict:
    """A question for Lucy without a hook job (ask_lucy). The lane comes from the caller."""
    if lane not in LANES:
        raise TaskError("lane must be personal or company", 400)
    title = " ".join((title or "").split())
    if not title:
        raise TaskError("title is required", 400)
    if len(title) > QUESTION_TITLE_MAX:
        raise TaskError(f"title is too long (max {QUESTION_TITLE_MAX})", 400)
    body = (body or "").strip() or None
    if body and len(body) > OWNER_BODY_MAX:
        raise TaskError(f"body is too long (max {OWNER_BODY_MAX})", 400)
    agent = " ".join((agent or "").split())[:AGENT_MAX] or "agent"
    qid = uuid.uuid4().hex
    with immediate() as conn:
        if task_id:
            t = conn.execute("SELECT lane FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if t is None:
                raise TaskError("task not found", 404)
            if t["lane"] != lane:
                raise TaskError("task is in another lane", 403)
        conn.execute(
            "INSERT INTO questions (id, task_id, job_id, pr_url, text, body, agent, lane, repo, created_at, status)"
            " VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, 'open')",
            (qid, task_id or None, (pr or "").strip()[:300] or None, title, body, agent, lane,
             (repo or "").strip()[:120] or None, _now()))
    return get_question(qid)  # type: ignore[return-value]


def create_kiwi_question(title: str, body: str | None, task_id: str | None, repo: str | None, pr: str | None) -> dict:
    """Lucy asks Kiwi (personal lane). The question waits with route_to='kiwi'; no webhook, no Telegram."""
    q = create_lucy_question("personal", "lucy", title, body, task_id, repo, pr)
    with immediate() as conn:
        conn.execute("UPDATE questions SET route_to = 'kiwi' WHERE id = ?", (q["id"],))
    return get_question(q["id"])  # type: ignore[return-value]


def get_question(question_id: str) -> dict | None:
    conn = connect()
    try:
        r = conn.execute(_Q_SELECT + " WHERE q.id = ?", (question_id,)).fetchone()
    finally:
        conn.close()
    return _question(r) if r else None


# ---- owner questions (Lucy asks the owner) --------------------------------

OWNER_QUESTION_STATUSES = ("open", "answered", "withdrawn")
OWNER_TITLE_MAX, OWNER_BODY_MAX, OWNER_ANSWER_MAX = 200, 5000, 5000


def _owner_q(r: sqlite3.Row) -> dict:
    out = {k: r[k] for k in ("id", "task_id", "repo", "pr", "title", "body", "created_at", "status", "answer",
                             "answered_at", "withdrawn_note", "withdrawn_at")}
    out.update(task_title=r["task_title"], lane=r["lane"], direction="owner")
    return out


_OQ_SELECT = ("SELECT q.*, t.title AS task_title, t.lane AS lane FROM owner_questions q"
              " LEFT JOIN tasks t ON t.id = q.task_id")


def create_owner_question(title: str, body: str | None, task_id: str | None, repo: str | None,
                          pr: str | None) -> dict:
    title = " ".join((title or "").split())
    if not title:
        raise TaskError("title is required", 400)
    if len(title) > OWNER_TITLE_MAX:
        raise TaskError(f"title is too long (max {OWNER_TITLE_MAX})", 400)
    body = (body or "").strip() or None
    if body and len(body) > OWNER_BODY_MAX:
        raise TaskError(f"body is too long (max {OWNER_BODY_MAX})", 400)
    qid = uuid.uuid4().hex
    with immediate() as conn:
        if task_id and conn.execute("SELECT 1 FROM tasks WHERE id = ?", (task_id,)).fetchone() is None:
            raise TaskError("task not found", 404)
        conn.execute("INSERT INTO owner_questions (id, task_id, repo, pr, title, body, created_at)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (qid, task_id or None, (repo or "").strip()[:120] or None, (pr or "").strip()[:300] or None,
                      title, body, _now()))
    return get_owner_question(qid)  # type: ignore[return-value]


def get_owner_question(qid: str) -> dict | None:
    conn = connect()
    try:
        r = conn.execute(_OQ_SELECT + " WHERE q.id = ?", (qid,)).fetchone()
    finally:
        conn.close()
    return _owner_q(r) if r else None


def list_owner_questions(status: str | None = "open") -> list[dict]:
    if status is not None and status not in OWNER_QUESTION_STATUSES:
        raise TaskError("status must be open, answered, or withdrawn for owner questions", 400)
    conn = connect()
    try:
        rows = conn.execute(_OQ_SELECT + " WHERE (? IS NULL OR q.status = ?) ORDER BY q.created_at DESC, q.rowid DESC",
                            (status, status)).fetchall()
    finally:
        conn.close()
    return [_owner_q(r) for r in rows]


def answer_owner_question(qid: str, answer: str) -> dict:
    answer = (answer or "").strip()
    if not answer:
        raise TaskError("answer is required", 400)
    if len(answer) > OWNER_ANSWER_MAX:
        raise TaskError(f"answer is too long (max {OWNER_ANSWER_MAX})", 400)
    with immediate() as conn:
        q = conn.execute("SELECT status FROM owner_questions WHERE id = ?", (qid,)).fetchone()
        if q is None:
            raise TaskError("question not found", 404)
        if q["status"] != "open":
            raise TaskError("question is not open", 409)
        conn.execute("UPDATE owner_questions SET status = 'answered', answer = ?, answered_at = ? WHERE id = ?",
                     (answer, _now(), qid))
    return get_owner_question(qid)  # type: ignore[return-value]


def _owner_task(r: sqlite3.Row) -> dict:
    """An open owner-only task shaped like an owner question row, with kind='task' and id = task id."""
    return {"id": r["id"], "task_id": r["id"], "repo": r["repo"], "pr": r["pr_url"], "title": r["title"],
            "body": r["body"], "created_at": r["created_at"], "status": "open", "answer": None, "answered_at": None,
            "withdrawn_note": None, "withdrawn_at": None, "task_title": r["title"], "lane": r["lane"],
            "direction": "owner", "kind": "task"}


_OWNER_OPEN_UNION = (
    "SELECT 'q' AS kind, id, created_at, rowid AS rid FROM owner_questions WHERE status = 'open'"
    f" UNION ALL SELECT 't' AS kind, id, created_at, rowid AS rid FROM tasks WHERE {OWNER_OPEN_SQL}")


def count_owner_inbox() -> int:
    """Open owner questions plus open owner-only tasks (the open list of 질문함, tab 용용)."""
    conn = connect()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM ({_OWNER_OPEN_UNION})").fetchone()[0]
    finally:
        conn.close()


def page_owner_inbox(page=1) -> tuple[list[dict], int]:
    """One page (100) of the open owner list: owner questions and owner-only tasks together, newest first."""
    from . import paging

    conn = connect()
    try:
        total = conn.execute(f"SELECT COUNT(*) FROM ({_OWNER_OPEN_UNION})").fetchone()[0]
        _, _, offset = paging.clamp(page, total)
        keys = conn.execute(f"SELECT kind, id FROM ({_OWNER_OPEN_UNION}) ORDER BY created_at DESC, rid DESC"
                            " LIMIT ? OFFSET ?", (paging.PAGE_SIZE, offset)).fetchall()
        out = []
        for k in keys:
            if k["kind"] == "t":
                out.append(_owner_task(conn.execute("SELECT * FROM tasks WHERE id = ?", (k["id"],)).fetchone()))
            else:
                out.append(_owner_q(conn.execute(_OQ_SELECT + " WHERE q.id = ?", (k["id"],)).fetchone()))
    finally:
        conn.close()
    return out, total


def count_open_badge(lane: str | None) -> int:
    """Open questions (any level) + open owner questions + open owner-only tasks, counted in SQL.
    lane "company": company only. "personal": everything not company (owner questions without a task included).
    None: all. Questions need a known lane, like `list_questions`."""
    if lane == "company":
        qf, of = "AND COALESCE(q.lane, t.lane) = 'company'", "AND t.lane = 'company'"
    elif lane == "personal":
        qf, of = "AND COALESCE(q.lane, t.lane) = 'personal'", "AND COALESCE(t.lane, '') != 'company'"
    else:
        qf, of = "", ""
    tf = {"company": "AND lane = 'company'", "personal": "AND lane = 'personal'"}.get(lane or "", "")
    conn = connect()
    try:
        n = conn.execute("SELECT COUNT(*) FROM questions q LEFT JOIN tasks t ON t.id = q.task_id WHERE q.status = 'open'"
                         f" AND COALESCE(q.lane, t.lane) IN ('personal', 'company') {qf}").fetchone()[0]
        n += conn.execute("SELECT COUNT(*) FROM owner_questions q LEFT JOIN tasks t ON t.id = q.task_id"
                          f" WHERE q.status = 'open' {of}").fetchone()[0]
        n += conn.execute(f"SELECT COUNT(*) FROM tasks WHERE {OWNER_OPEN_SQL} AND lane IN ('personal', 'company') {tf}").fetchone()[0]
        return n
    finally:
        conn.close()


def list_owner_tasks(lanes: tuple[str, ...] = LANES) -> list[dict]:
    """Open owner-only tasks of the given lanes, newest first."""
    conn = connect()
    try:
        rows = conn.execute(f"SELECT * FROM tasks WHERE {OWNER_OPEN_SQL} ORDER BY created_at DESC, rowid DESC").fetchall()
    finally:
        conn.close()
    return [_owner_task(r) for r in rows if r["lane"] in lanes]


def answer_owner_task(task_id: str, answer: str | None) -> dict:
    """The owner closes an owner-only task from 질문함. A non-empty answer is appended to the body as a note.

    Return a dict shaped like an answered owner question (id = task id) for the owner_answered event."""
    answer = (answer or "").strip()
    if len(answer) > OWNER_ANSWER_MAX:
        raise TaskError(f"answer is too long (max {OWNER_ANSWER_MAX})", 400)
    now = _now()
    with immediate() as conn:
        r = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if r is None or not r["owner_only"]:
            raise TaskError("owner task not found", 404)
        if r["status"] in ("done", "closed", "archived"):
            raise TaskError("task is already finished", 409)
        body = append_to_body(r["body"], answer, "owner") if answer else r["body"]
        conn.execute("UPDATE tasks SET status = 'done', body = ?, updated_at = ? WHERE id = ?", (body, now, task_id))
        if answer:
            conn.execute("INSERT INTO task_revisions (task_id, field, old_value, new_value, actor, created_at)"
                         " VALUES (?, 'body', ?, ?, 'owner', ?)", (task_id, r["body"], body, now))
    return {"id": task_id, "task_id": task_id, "repo": r["repo"], "pr": r["pr_url"], "title": r["title"],
            "answer": answer or "(용용이 완료함)", "answered_at": now, "kind": "task"}


OWNER_TASK_PREFIX = "[주인 할 일]"


def migrate_owner_tasks(conn: sqlite3.Connection | None = None) -> int:
    """Mark open tasks whose title starts with "[주인 할 일]" as owner-only. Idempotent: a second run changes 0 rows.

    Done, closed and archived tasks are not touched. Only owner_only and updated_at change.
    """
    own = conn is None
    if own:
        conn = _open(db_path())
    try:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        try:
            n = conn.execute(
                "UPDATE tasks SET owner_only = 1, updated_at = ? WHERE owner_only = 0"
                " AND substr(title, 1, ?) = ? AND status NOT IN ('done', 'closed', 'archived')",
                (_now(), len(OWNER_TASK_PREFIX), OWNER_TASK_PREFIX)).rowcount
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        if own:
            conn.close()
    return n


def withdraw_owner_question(qid: str, note: str | None) -> dict:
    """Lucy takes back an open owner question. It leaves the open list and stays in the archive with the note."""
    note = " ".join((note or "").split())[:500] or None
    with immediate() as conn:
        q = conn.execute("SELECT status FROM owner_questions WHERE id = ?", (qid,)).fetchone()
        if q is None:
            raise TaskError("question not found", 404)
        if q["status"] != "open":
            raise TaskError("question is not open", 409)
        conn.execute("UPDATE owner_questions SET status = 'withdrawn', withdrawn_note = ?, withdrawn_at = ?"
                     " WHERE id = ?", (note, _now(), qid))
    return get_owner_question(qid)  # type: ignore[return-value]


def _settle(conn, task_id: str | None) -> None:
    """After a question closes: when none is open, give the task an honest end status."""
    if not task_id:
        return
    r = conn.execute("SELECT status, job_result FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if r is None or r["status"] != "needs_answer" or _open_count(conn, task_id):
        return
    end = "done" if r["job_result"] == "done" else "failed"
    conn.execute("UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?", (end, _now(), task_id))


def _open_question(conn, question_id: str) -> sqlite3.Row:
    q = conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone()
    if q is None:
        raise TaskError("question not found", 404)
    if q["status"] != "open":
        raise TaskError("question is not open", 409)
    return q


def tasks_with_prefix(prefix: str) -> list[str]:
    with connect() as conn:
        return [r["id"] for r in conn.execute("SELECT id FROM tasks WHERE id LIKE ? LIMIT 2", (prefix + "%",))]


def resolve_task_id(token: str) -> str | None:
    """Full task id for a full 32-hex id or a unique prefix of 8+ hex characters. None: no match or ambiguous."""
    t = token.lower()
    if not (8 <= len(t) <= 32) or any(c not in "0123456789abcdef" for c in t):
        return None
    with connect() as conn:
        rows = conn.execute("SELECT id FROM tasks WHERE id = ? OR id LIKE ? LIMIT 2", (t, t + "%")).fetchall()
    ids = {r["id"] for r in rows}
    exact = [i for i in ids if i == t]
    if exact:
        return exact[0]
    return next(iter(ids)) if len(ids) == 1 else None


def close_question(question_id: str, answer: str | None, followup_task_id: str | None = None) -> None:
    with immediate() as conn:
        q = _open_question(conn, question_id)
        conn.execute("UPDATE questions SET status = 'answered', answer = ?, answered_at = ?, followup_task_id = ?"
                     " WHERE id = ?", (answer, _now(), followup_task_id, question_id))
        _settle(conn, q["task_id"])


def answer_from_first_responder(question_id: str, answer: str) -> bool:
    """Close a question that still waits for Hermes or the LLM. False when the fallback or Lucy already has it."""
    with immediate() as conn:
        q = conn.execute("SELECT task_id FROM questions WHERE id = ? AND status = 'open' AND route_to = 'hermes'",
                         (question_id,)).fetchone()
        if q is None:
            return False
        conn.execute("UPDATE questions SET status = 'answered', answer = ?, answered_at = ? WHERE id = ?",
                     (answer, _now(), question_id))
        _settle(conn, q["task_id"])
    return True


def escalate_question(question_id: str, answer: str | None, reason: str | None = None,
                      followup_task_id: str | None = None) -> dict:
    """Mark the question escalated and make one owner question (same list as ask_owner). Return the owner question."""
    with immediate() as conn:
        q = _open_question(conn, question_id)
        t = conn.execute("SELECT * FROM tasks WHERE id = ?", (q["task_id"],)).fetchone() if q["task_id"] else None
        title = " ".join(q["text"].split())
        title = title[:OWNER_TITLE_MAX - 1] + ("…" if len(title) > OWNER_TITLE_MAX else "")
        lines = []
        if q["body"]:
            lines.append(q["body"])
        if answer:
            lines.append(f"Lucy 답변: {answer}")
        if q["agent"]:
            lines.append(f"질문한 에이전트: {q['agent']}")
        if reason:
            lines.append(reason)
        pr = q["pr_url"] or (t["pr_url"] if t else None)
        now, new_id = _now(), uuid.uuid4().hex
        conn.execute(
            "INSERT INTO owner_questions (id, task_id, repo, pr, title, body, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (new_id, q["task_id"], q["repo"] or (t["repo"] if t else None), pr, title,
             "\n".join(lines)[:OWNER_BODY_MAX] or None, now))
        conn.execute("UPDATE questions SET status = 'escalated', answer = ?, answered_at = ?, followup_task_id = ?"
                     " WHERE id = ?", (answer, now, followup_task_id, question_id))
        _settle(conn, q["task_id"])
    return get_owner_question(new_id)  # type: ignore[return-value]


def mark_sent_to_hermes(question_id: str) -> bool:
    """Record that the question went to Hermes first. Only for an open question not yet routed."""
    with immediate() as conn:
        cur = conn.execute("UPDATE questions SET route_to = 'hermes', hermes_sent_at = ?"
                           " WHERE id = ? AND status = 'open' AND route_to IS NULL", (_now(), question_id))
        return cur.rowcount == 1


LEVEL_LABEL = {"hermes": "Hermes", "muse": "Muse", "tachikoma": "Tachikoma"}


def hand_to_lucy(question_id: str, note: str | None = None, from_levels: tuple[str, ...] = ("hermes",),
                 who: str = "hermes") -> dict | None:
    """Move an open question that sits at one of `from_levels` to Lucy. Return it, or None when it is not (or no more) there.

    One caller wins: the UPDATE only matches the given route_to values. Hermes/Muse escalate and both timeouts use it.
    """
    marks = ",".join("?" * len(from_levels))
    with immediate() as conn:
        q = conn.execute("SELECT body FROM questions WHERE id = ?", (question_id,)).fetchone()
        if q is None:
            raise TaskError("question not found", 404)
        body = q["body"]
        if note:
            body = ((body + "\n\n") if body else "") + f"{LEVEL_LABEL.get(who, who)} 메모: {note}"
        cur = conn.execute("UPDATE questions SET route_to = 'lucy', body = ? WHERE id = ? AND status = 'open'"
                           f" AND route_to IN ({marks})", (body[:OWNER_BODY_MAX] if body else None, question_id,
                                                           *from_levels))
        if cur.rowcount != 1:
            return None
    return get_question(question_id)


def hand_to_muse(question_id: str, note: str | None = None, from_levels: tuple[str | None, ...] = ("hermes",),
                 who: str = "hermes") -> dict | None:
    """Move an open question at Hermes (or not yet routed: None) to the Muse level. Return it, or None for a loser.

    One conditional UPDATE decides the winner, so the Muse webhook goes out at most once per question.
    """
    levels = [lv for lv in from_levels if lv is not None]
    cond = f"route_to IN ({','.join('?' * len(levels))})" if levels else "0"
    if None in from_levels:
        cond = f"({cond} OR route_to IS NULL)"
    with immediate() as conn:
        q = conn.execute("SELECT body FROM questions WHERE id = ?", (question_id,)).fetchone()
        if q is None:
            raise TaskError("question not found", 404)
        body = q["body"]
        if note:
            body = ((body + "\n\n") if body else "") + f"{LEVEL_LABEL.get(who, who)} 메모: {note}"
        cur = conn.execute("UPDATE questions SET route_to = 'muse', muse_sent_at = ?, body = ?"
                           f" WHERE id = ? AND status = 'open' AND {cond}",
                           (_now(), body[:OWNER_BODY_MAX] if body else None, question_id, *levels))
        if cur.rowcount != 1:
            return None
    return get_question(question_id)


def muse_timed_out(cutoff: str) -> list[str]:
    """Ids of open questions that went to the Muse level at or before `cutoff` (UTC ISO) and are still there."""
    conn = connect()
    try:
        rows = conn.execute("SELECT id FROM questions WHERE status = 'open' AND route_to = 'muse'"
                            " AND muse_sent_at <= ? ORDER BY muse_sent_at", (cutoff,)).fetchall()
    finally:
        conn.close()
    return [r["id"] for r in rows]


def hermes_timed_out(cutoff: str) -> list[str]:
    """Ids of open questions that went to Hermes at or before `cutoff` (UTC ISO) and are still with Hermes."""
    conn = connect()
    try:
        rows = conn.execute("SELECT id FROM questions WHERE status = 'open' AND route_to = 'hermes'"
                            " AND hermes_sent_at <= ? ORDER BY hermes_sent_at", (cutoff,)).fetchall()
    finally:
        conn.close()
    return [r["id"] for r in rows]


def lucy_timed_out(cutoff: str) -> list[str]:
    """Ids of open questions that sit with Lucy (not Hermes, no follow-up job running) since before `cutoff`.

    The clock starts when the question was asked: Hermes' few minutes count too.
    """
    conn = connect()
    try:
        rows = conn.execute("SELECT id FROM questions WHERE status = 'open' AND (route_to IS NULL OR route_to = 'lucy')"
                            " AND follow_up_job_id IS NULL AND created_at <= ? ORDER BY created_at",
                            (cutoff,)).fetchall()
    finally:
        conn.close()
    return [r["id"] for r in rows]


def close_task_questions(task_id: str, agent: str, answer: str) -> int:
    """Close the open questions one agent asked about a task (e.g. the PR was merged meanwhile). Return how many."""
    with immediate() as conn:
        cur = conn.execute("UPDATE questions SET status = 'answered', answer = ?, answered_at = ?"
                           " WHERE task_id = ? AND agent = ? AND status = 'open'", (answer, _now(), task_id, agent))
        _settle(conn, task_id)
        return cur.rowcount


def close_pr_questions(task_id: str, pr_urls: list[str], answer: str) -> int:
    """Close every open question linked to these PRs (same task, or a question that names the PR). No webhook."""
    urls = [u for u in pr_urls if u]
    with immediate() as conn:
        marks = ",".join("?" for _ in urls) or "NULL"
        rows = conn.execute(f"SELECT id, task_id FROM questions WHERE status = 'open'"
                            f" AND (pr_url IN ({marks}) OR (task_id = ? AND pr_url IS NULL AND agent = 'tachikoma'))",
                            (*urls, task_id)).fetchall()
        for r in rows:
            conn.execute("UPDATE questions SET status = 'answered', answer = ?, answered_at = ? WHERE id = ?",
                         (answer, _now(), r["id"]))
        for tid in {r["task_id"] for r in rows if r["task_id"]}:
            _settle(conn, tid)
        return len(rows)


def reserve_follow_up(question_id: str) -> tuple[dict, dict]:
    """Take the running slot for a follow-up job. Return (question, task). The question stays open."""
    with immediate() as conn:
        q = _open_question(conn, question_id)
        r = conn.execute("SELECT * FROM tasks WHERE id = ?", (q["task_id"],)).fetchone()
        task = _row(r)
        if task["status"] != "needs_answer":
            raise TaskError("task is not waiting for an answer", 409)
        if task["lane"] != "personal":
            raise TaskError("follow-up is only for the personal lane", 409)
        if not task["repo"]:
            raise TaskError("task has no repo", 409)
        busy = conn.execute("SELECT COUNT(*) FROM tasks WHERE lane = ? AND status = 'running' AND id != ?",
                            (task["lane"], task["id"])).fetchone()[0]
        if busy >= load_settings().max_concurrent:
            raise TaskError("bot already has a running task", 409)
        now = _now()
        conn.execute(
            "UPDATE tasks SET status = 'running', claimed_by = 'lara', dispatch_status = 'sending',"
            " dispatched_at = ?, updated_at = ?, resume_status = 'needs_answer', job_id = NULL,"
            " next_attempt_at = NULL WHERE id = ?", (now, now, task["id"]))
    return dict(q), get_task(task["id"])  # type: ignore[return-value]


def abort_follow_up(task_id: str, note: str) -> None:
    """The follow-up POST failed. Free the slot. The question stays open. No retry count."""
    with immediate() as conn:
        conn.execute(
            "UPDATE tasks SET status = 'needs_answer', claimed_by = NULL, dispatch_status = 'failed',"
            " dispatch_note = ?, updated_at = ? WHERE id = ? AND status = 'running'",
            (note[:500], _now(), task_id))


def finish_follow_up(question_id: str, answer: str, job_id: str | None, branch: str | None = None) -> None:
    with immediate() as conn:
        q = conn.execute("SELECT task_id FROM questions WHERE id = ?", (question_id,)).fetchone()
        conn.execute(
            "UPDATE questions SET status = 'answered', answer = ?, answered_at = ?, follow_up_job_id = ?"
            " WHERE id = ?", (answer, _now(), job_id, question_id))
        if branch:
            conn.execute("UPDATE tasks SET job_branch = ? WHERE id = ?", (branch, q["task_id"]))


def answered_questions(task_id: str) -> list[dict]:
    conn = connect()
    try:
        rows = conn.execute("SELECT * FROM questions WHERE task_id = ? AND status = 'answered'"
                            " AND answer IS NOT NULL ORDER BY created_at, rowid", (task_id,)).fetchall()
    finally:
        conn.close()
    return [{k: r[k] for k in _QUESTION_KEYS} for r in rows]


# --- webhook dedup, agent presence, agent usage ---
AGENTS = ("lucy", "lara", "motoko", "tachikoma")
REPORT_AGENTS = ("lucy", "motoko", "muse")


def claim_webhook(job_id: str) -> bool:
    """Return True once per job id. A second call for the same job returns False."""
    with immediate() as conn:
        cur = conn.execute("INSERT OR IGNORE INTO webhook_posts (job_id, sent_at) VALUES (?, ?)", (job_id, _now()))
        return cur.rowcount == 1


def register_lucy_event(event_id: str, kind: str, task_id, job_id, payload: str, first_to: str | None = None) -> bool:
    """Store one Lucy webhook event. True only the first time for this event_id (so it is sent once).
    first_to='muse': the event is in the Miu stage (muse_sent_at starts the fallback timer)."""
    now = _now()
    with immediate() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO lucy_events (event_id, kind, task_id, job_id, payload, created_at, last_sent_at,"
            " first_to, muse_sent_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (event_id, kind, task_id, job_id, payload, now, now, first_to, now if first_to else None))
        return cur.rowcount == 1


def get_lucy_event(event_id: str) -> dict | None:
    conn = connect()
    try:
        r = conn.execute("SELECT * FROM lucy_events WHERE event_id = ?", (event_id,)).fetchone()
    finally:
        conn.close()
    return dict(r) if r else None


def lucy_event_stage(row: dict) -> str:
    """'muse' while the event waits for Miu (first_to muse, not escalated), else 'lucy'."""
    return "muse" if row.get("first_to") == "muse" and not row.get("escalated_at") else "lucy"


# Lucy-stage and still open for work: nobody claimed it, or Miu claimed it and then escalated it to Lucy.
_LUCY_OPEN = ("(claimed_by IS NULL OR (escalated_at IS NOT NULL AND claimed_by = escalated_by))"
              " AND (first_to IS NULL OR escalated_at IS NOT NULL)")


def claim_lucy_event(event_id: str, by: str, role: str | None = None) -> tuple[bool, dict | None]:
    """First claim wins. Return (True, row), or (False, row with claimed_by and claimed_at), or (False, None).
    After Miu escalated an event she claimed, Lucy may claim it once more (claimed_by becomes Lucy). Miu may not
    claim an escalated event."""
    with immediate() as conn:
        cur = conn.execute(
            "UPDATE lucy_events SET claimed_by = ?, claimed_at = ? WHERE event_id = ? AND (claimed_by IS NULL OR"
            " (escalated_at IS NOT NULL AND claimed_by = escalated_by AND claimed_by <> ?))"
            " AND (? IS NULL OR escalated_at IS NULL)",
            (by, _now(), event_id, by, role if role == "muse" else None))
        r = conn.execute("SELECT * FROM lucy_events WHERE event_id = ?", (event_id,)).fetchone()
        return cur.rowcount == 1, (dict(r) if r else None)


def escalate_lucy_event(event_id: str, by: str, note: str | None) -> tuple[bool, dict | None]:
    """Move a Miu-stage event to Lucy (once). Allowed when it is unclaimed or claimed by `by`. Return (moved, row).
    last_sent_at and send_count restart, so the Lucy resend runs from here."""
    now = _now()
    with immediate() as conn:
        cur = conn.execute(
            "UPDATE lucy_events SET escalated_at = ?, escalated_by = ?, escalate_note = ?, last_sent_at = ?,"
            " send_count = 1 WHERE event_id = ? AND first_to = 'muse' AND escalated_at IS NULL"
            " AND (claimed_by IS NULL OR claimed_by = ?)", (now, by, note, now, event_id, by))
        r = conn.execute("SELECT * FROM lucy_events WHERE event_id = ?", (event_id,)).fetchone()
        return cur.rowcount == 1, (dict(r) if r else None)


def muse_stage_timed_out(cutoff: str) -> list[dict]:
    """Miu-stage events nobody claimed since before cutoff."""
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT * FROM lucy_events WHERE first_to = 'muse' AND escalated_at IS NULL AND claimed_by IS NULL"
            " AND stopped = 0 AND muse_sent_at <= ? ORDER BY created_at", (cutoff,)).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def pending_lucy_events(include_lucy: bool, limit: int = 100) -> list[dict]:
    """Miu-stage unclaimed events, and (include_lucy) escalated events Lucy did not claim. Oldest first."""
    sql = ("SELECT * FROM lucy_events WHERE stopped = 0 AND ((first_to = 'muse' AND escalated_at IS NULL"
           " AND claimed_by IS NULL)")
    if include_lucy:
        sql += " OR (escalated_at IS NOT NULL AND (claimed_by IS NULL OR claimed_by = escalated_by))"
    sql += ") ORDER BY created_at LIMIT ?"
    conn = connect()
    try:
        rows = conn.execute(sql, (limit,)).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def due_lucy_events(cutoff: str, max_resends: int) -> list[dict]:
    """Unclaimed Lucy-stage events whose last send is older than cutoff and that may still be sent again."""
    conn = connect()
    try:
        rows = conn.execute(
            f"SELECT * FROM lucy_events WHERE {_LUCY_OPEN} AND stopped = 0 AND send_count < ?"
            " AND last_sent_at <= ? ORDER BY created_at", (1 + max_resends, cutoff)).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def mark_lucy_resend(event_id: str, cutoff: str, max_resends: int, now: str | None = None) -> int:
    """Count one more send. Return the new send_count, or 0 when it is not due (claimed, used up, too soon)."""
    with immediate() as conn:
        cur = conn.execute(
            "UPDATE lucy_events SET send_count = send_count + 1, last_sent_at = ? WHERE event_id = ?"
            f" AND {_LUCY_OPEN} AND stopped = 0 AND send_count < ? AND last_sent_at <= ?",
            (now or _now(), event_id, 1 + max_resends, cutoff))
        if cur.rowcount != 1:
            return 0
        return conn.execute("SELECT send_count FROM lucy_events WHERE event_id = ?", (event_id,)).fetchone()[0]


def stop_lucy_event(event_id: str) -> None:
    with immediate() as conn:
        conn.execute("UPDATE lucy_events SET stopped = 1 WHERE event_id = ?", (event_id,))


def job_questions(task_id: str, job_id: str | None) -> list[dict]:
    """Open questions that one job stored. Return id and text only."""
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT id, text FROM questions WHERE task_id = ? AND job_id IS ? AND status = 'open'"
            " ORDER BY created_at, rowid", (task_id, job_id or None)).fetchall()
    finally:
        conn.close()
    return [{"id": r["id"], "text": r["text"]} for r in rows]


def touch_agent(agent: str) -> None:
    with immediate() as conn:
        conn.execute("INSERT INTO agent_seen (agent, seen_at) VALUES (?, ?)"
                     " ON CONFLICT(agent) DO UPDATE SET seen_at = excluded.seen_at", (agent, _now()))


def kv_get(key: str) -> str | None:
    conn = connect()
    try:
        r = conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return r[0] if r else None
    finally:
        conn.close()


def kv_set(key: str, value: str) -> None:
    with immediate() as conn:
        conn.execute("INSERT INTO kv (key, value, updated_at) VALUES (?, ?, ?)"
                     " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                     (key, value, _now()))


def agents_seen() -> dict[str, str]:
    conn = connect()
    try:
        return {r["agent"]: r["seen_at"] for r in conn.execute("SELECT agent, seen_at FROM agent_seen")}
    finally:
        conn.close()


def record_agent_usage(agent: str, percent_used: float, plan_note: str | None, reset_at: int | None = None) -> dict:
    now = _now()
    with immediate() as conn:
        conn.execute("INSERT INTO agent_usage (agent, percent_used, plan_note, recorded_at, reset_at)"
                     " VALUES (?, ?, ?, ?, ?)", (agent, percent_used, plan_note, now, reset_at))
    return {"agent": agent, "percent_used": percent_used, "plan_note": plan_note, "recorded_at": now,
            "reset_at": reset_at}


def latest_agent_reset(agent: str) -> int | None:
    """Unix time of the newest reset time this agent reported (report_usage or a 문서함 note), or None."""
    conn = connect()
    try:
        r = conn.execute("SELECT reset_at FROM agent_usage WHERE agent = ? AND reset_at IS NOT NULL"
                         " ORDER BY id DESC LIMIT 1", (agent,)).fetchone()
    finally:
        conn.close()
    return r[0] if r else None


def agent_resets_between(agent: str, t0: int, t1: int) -> list[int]:
    """Distinct stored reset times (unix) of one agent inside [t0, t1], oldest first."""
    conn = connect()
    try:
        rows = conn.execute("SELECT DISTINCT reset_at FROM agent_usage WHERE agent = ? AND reset_at BETWEEN ? AND ?"
                            " ORDER BY reset_at", (agent, t0, t1)).fetchall()
    finally:
        conn.close()
    return [r[0] for r in rows]


def latest_agent_usage(agent: str) -> dict | None:
    conn = connect()
    try:
        r = conn.execute("SELECT agent, percent_used, plan_note, recorded_at FROM agent_usage"
                         " WHERE agent = ? ORDER BY id DESC LIMIT 1", (agent,)).fetchone()
    finally:
        conn.close()
    return dict(r) if r else None


def agent_usage_since(agent: str, cutoff: str) -> list[dict]:
    """Self-reported usage rows of one agent since `cutoff` (ISO text), oldest first."""
    conn = connect()
    try:
        rows = conn.execute("SELECT percent_used, recorded_at FROM agent_usage"
                            " WHERE agent = ? AND recorded_at >= ? ORDER BY id", (agent, cutoff)).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


# ---- 관련 기록: everything that points at one task (backlinks on the task page) ----------------

OWNER_MARKS = ("(용용 답변)", "(용용이 닫음)")
LINK_LIMIT = 50


def _who_answered(q: dict) -> str:
    """hermes | lucy | owner for an answered or escalated question."""
    if (q.get("answer") or "").startswith(OWNER_MARKS):
        return "owner"
    if q["status"] == "answered" and (q.get("route_to") or "") == "hermes":
        return "hermes"  # Hermes or its free-LLM fallback closed it before Lucy saw it
    return "lucy"


def task_links(task_id: str) -> dict:
    """Records about one task, newest first: work events, questions by who answered them, owner questions.
    Keys: events, hermes, lucy, owner, open (questions nobody answered yet)."""
    conn = connect()
    try:
        evs = [dict(r) for r in conn.execute(
            "SELECT id, kind, result, actor, note, pr, created_at FROM events WHERE task_id = ? ORDER BY id DESC LIMIT ?",
            (task_id, LINK_LIMIT))]
        qs = [dict(r) for r in conn.execute(
            "SELECT id, text, agent, status, answer, answered_at, route_to, created_at FROM questions"
            " WHERE task_id = ? ORDER BY created_at DESC LIMIT ?", (task_id, LINK_LIMIT))]
        oqs = [dict(r) for r in conn.execute(
            "SELECT id, title, status, answer, answered_at, created_at FROM owner_questions"
            " WHERE task_id = ? OR source_task_id = ? ORDER BY created_at DESC LIMIT ?", (task_id, task_id, LINK_LIMIT))]
    finally:
        conn.close()
    out: dict[str, list] = {"events": evs, "hermes": [], "lucy": [], "owner": [], "open": []}
    for q in qs:
        if q["status"] == "open":
            q["holder"] = (q.get("route_to") or "") if (q.get("route_to") or "") in ("hermes", "muse") else "lucy"
            out["open"].append(q)
        else:
            out[_who_answered(q)].append({**q, "title": q["text"]})
    for q in oqs:
        if q["status"] == "open":
            out["open"].append({**q, "text": q["title"], "holder": "owner"})
        else:
            out["owner"].append(q)
    return out
