-- Fixer schema. SQLite is the source of truth. Every statement is idempotent.
CREATE TABLE IF NOT EXISTS tasks (
    id         TEXT PRIMARY KEY,
    lane       TEXT NOT NULL CHECK (lane IN ('personal', 'company')),
    title      TEXT NOT NULL CHECK (length(title) > 0),
    body       TEXT,
    status     TEXT NOT NULL DEFAULT 'new' CHECK (status IN (
        'new', 'held', 'prep', 'approved', 'queued', 'running',
        'done', 'failed', 'escalated', 'closed', 'archived')),
    triage     TEXT CHECK (triage IS NULL OR triage IN ('now', 'later', 'prep')),
    source_key TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    repo            TEXT,
    prompt          TEXT,
    job_id          TEXT,
    dispatch_status TEXT,
    dispatched_at   TEXT,
    dispatch_note   TEXT,
    retry_count     INTEGER NOT NULL DEFAULT 0,
    claimed_by      TEXT,
    pr_url          TEXT,
    result_note     TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_lane_status ON tasks (lane, status);
CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_source_key ON tasks (source_key) WHERE source_key IS NOT NULL;

-- Unused in this version. Later jobs fill these tables.
CREATE TABLE IF NOT EXISTS queue (
    id         TEXT PRIMARY KEY,
    task_id    TEXT NOT NULL REFERENCES tasks (id),
    state      TEXT NOT NULL DEFAULT 'waiting',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS locks (
    name       TEXT PRIMARY KEY,
    holder     TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS opinions (
    id         TEXT PRIMARY KEY,
    task_id    TEXT NOT NULL REFERENCES tasks (id),
    author     TEXT NOT NULL,
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL
);
