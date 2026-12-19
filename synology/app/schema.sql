-- Fixer schema. SQLite is the source of truth. Every statement is idempotent.
CREATE TABLE IF NOT EXISTS tasks (
    id         TEXT PRIMARY KEY,
    lane       TEXT NOT NULL CHECK (lane IN ('personal', 'company')),
    title      TEXT NOT NULL CHECK (length(title) > 0),
    body       TEXT,
    status     TEXT NOT NULL DEFAULT 'new' CHECK (status IN (
        'new', 'held', 'prep', 'approved', 'queued', 'running',
        'done', 'failed', 'escalated', 'closed', 'archived', 'needs_answer')),
    triage     TEXT CHECK (triage IS NULL OR triage IN ('now', 'later', 'prep')),
    priority   TEXT,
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
    result_note     TEXT,
    next_attempt_at TEXT,
    resume_status   TEXT,
    due             TEXT,
    timeout_min     INTEGER,
    base            TEXT,
    sent_prompt     TEXT,
    job_branch      TEXT,
    job_result      TEXT,
    finished_at     TEXT,
    owner_only      INTEGER NOT NULL DEFAULT 0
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

-- Questions for Lucy: Lara `## 질문` items from a hook job, or ask_lucy from any agent (no job, task_id may be empty).
CREATE TABLE IF NOT EXISTS questions (
    id               TEXT PRIMARY KEY,
    task_id          TEXT REFERENCES tasks (id),
    job_id           TEXT,
    pr_url           TEXT,
    text             TEXT NOT NULL,
    body             TEXT,
    agent            TEXT,
    lane             TEXT,
    repo             TEXT,
    created_at       TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'answered', 'escalated')),
    answer           TEXT,
    answered_at      TEXT,
    follow_up_job_id TEXT,
    route_to         TEXT,  -- NULL: Lucy as before. 'hermes': sent to Hermes first. 'muse': Muse level. 'lucy': escalated or timed out. 'kiwi': Lucy asked Pickle Kiwi (ask_kiwi).
    hermes_sent_at   TEXT,
    muse_sent_at     TEXT,
    followup_task_id TEXT  -- full id of the follow-up task the answer promises (NULL: none)
);
CREATE INDEX IF NOT EXISTS idx_questions_status ON questions (status, created_at);
CREATE INDEX IF NOT EXISTS idx_questions_task ON questions (task_id);

-- Questions that Lucy asks the owner (Yongjin) with ask_owner. The owner answers on the 질문함 page.
CREATE TABLE IF NOT EXISTS owner_questions (
    id          TEXT PRIMARY KEY,
    task_id     TEXT REFERENCES tasks (id),
    repo        TEXT,
    pr          TEXT,
    title       TEXT NOT NULL,
    body        TEXT,
    created_at  TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'answered', 'withdrawn')),
    answer      TEXT,
    answered_at TEXT,
    source_task_id TEXT,
    withdrawn_note TEXT,
    withdrawn_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_owner_questions_status ON owner_questions (status, created_at);

-- OAuth connector. Tokens, codes, and requests are stored as SHA-256 hashes or random ids. No raw token.
CREATE TABLE IF NOT EXISTS oauth_clients (
    client_id     TEXT PRIMARY KEY,
    client_name   TEXT NOT NULL,
    redirect_uris TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS oauth_requests (
    id             TEXT PRIMARY KEY,
    client_id      TEXT NOT NULL,
    redirect_uri   TEXT NOT NULL,
    state          TEXT,
    code_challenge TEXT NOT NULL,
    expires_at     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS oauth_codes (
    code_hash      TEXT PRIMARY KEY,
    client_id      TEXT NOT NULL,
    redirect_uri   TEXT NOT NULL,
    code_challenge TEXT NOT NULL,
    scope          TEXT NOT NULL,
    expires_at     TEXT NOT NULL,
    used_at        TEXT,
    agent          TEXT,
    role           TEXT,
    lanes          TEXT
);
CREATE TABLE IF NOT EXISTS oauth_tokens (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash   TEXT NOT NULL UNIQUE,
    client_id    TEXT NOT NULL,
    client_name  TEXT NOT NULL,
    scope        TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    last_used_at TEXT,
    revoked_at   TEXT,
    agent        TEXT,
    role         TEXT,
    lanes        TEXT,
    refresh_hash TEXT,
    refresh_expires_at TEXT
);

CREATE TABLE IF NOT EXISTS telegram_alerts (
    alert_key TEXT PRIMARY KEY,
    day       TEXT NOT NULL,
    sent_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS usage_samples (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    observed_at TEXT NOT NULL,
    job_id      TEXT,
    five_util   REAL,
    five_reset  INTEGER,
    seven_util  REAL,
    seven_reset INTEGER
);
CREATE INDEX IF NOT EXISTS usage_samples_at ON usage_samples (observed_at);

-- One row per hook job end that was posted (or tried) to the Lucy webhook. Dedup by job id.
CREATE TABLE IF NOT EXISTS webhook_posts (
    job_id  TEXT PRIMARY KEY,
    sent_at TEXT NOT NULL
);

-- One row per event sent to the Lucy webhook, keyed by its stable event_id. Dedup, claim and resend state.
CREATE TABLE IF NOT EXISTS lucy_events (
    event_id     TEXT PRIMARY KEY,
    kind         TEXT NOT NULL,
    task_id      TEXT,
    job_id       TEXT,
    payload      TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    last_sent_at TEXT NOT NULL,
    send_count   INTEGER NOT NULL DEFAULT 1,
    claimed_by   TEXT,
    claimed_at   TEXT,
    stopped      INTEGER NOT NULL DEFAULT 0,
    first_to     TEXT,
    muse_sent_at TEXT,
    escalated_at TEXT,
    escalated_by TEXT,
    escalate_note TEXT
);

-- Last time each named agent was seen (lucy, lara, motoko by token; tachikoma by scheduler tick).
-- Small key-value cache. gbrain_agents = the last good GBrain agent list (JSON), so a restart renders fast.
CREATE TABLE IF NOT EXISTS kv (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Settings the owner can change without a rebuild (read through settings_store). Secrets never live here.
CREATE TABLE IF NOT EXISTS app_settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_seen (
    agent   TEXT PRIMARY KEY,
    seen_at TEXT NOT NULL
);

-- Usage samples that an agent reports itself (Lucy through the report_usage MCP tool).
CREATE TABLE IF NOT EXISTS agent_usage (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    agent        TEXT NOT NULL,
    percent_used REAL NOT NULL,
    plan_note    TEXT,
    recorded_at  TEXT NOT NULL,
    event_id     INTEGER,
    reset_at     INTEGER
);
CREATE INDEX IF NOT EXISTS agent_usage_agent ON agent_usage (agent, id);

-- Image attachments. Files live in {FIXER_DATA_DIR}/attachments/<task_id>/.
CREATE TABLE IF NOT EXISTS attachments (
    id         TEXT PRIMARY KEY,
    task_id    TEXT NOT NULL REFERENCES tasks (id),
    filename   TEXT NOT NULL,
    mime       TEXT NOT NULL,
    size       INTEGER NOT NULL,
    sha256     TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attachments_task ON attachments (task_id);

-- Event log (문서함). One row per Lucy report or per MCP state change. Read at /events.
CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT NOT NULL,
    task_id    TEXT,
    repo       TEXT,
    pr         TEXT,
    result     TEXT NOT NULL,
    note       TEXT,
    actor      TEXT NOT NULL,
    day        TEXT NOT NULL,
    created_at TEXT NOT NULL,
    tags       TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_day ON events (day, id);
CREATE INDEX IF NOT EXISTS idx_events_task ON events (task_id, id);
CREATE INDEX IF NOT EXISTS idx_events_created ON events (created_at);
CREATE INDEX IF NOT EXISTS idx_events_kind ON events (kind, id);
CREATE INDEX IF NOT EXISTS idx_events_result ON events (result, id);

-- GitHub facts for /repos. A background loop writes them (automerge.refresh_github). The page reads only these tables.
CREATE TABLE IF NOT EXISTS gh_repos (
    repo    TEXT PRIMARY KEY,
    seen_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS gh_ci (
    repo       TEXT PRIMARY KEY,
    has_ci     INTEGER NOT NULL,
    checked_at TEXT NOT NULL
);

-- Per-repo auto merge policy. No row = built-in default (auto merge on for menkinds/fixer and menkinds/parts).
CREATE TABLE IF NOT EXISTS repo_policy (
    repo        TEXT PRIMARY KEY,
    auto_merge  INTEGER NOT NULL DEFAULT 0,
    deploy_task TEXT,
    has_ci      INTEGER NOT NULL DEFAULT 1,
    updated_at  TEXT NOT NULL
);

-- What FIXER does after a job opened a PR: wait for CI, merge, deploy, check main CI.
-- stage: pending | ci_wait | deploy_wait | mainci_wait | review (Lucy has it) | done | handed_off | closed
CREATE TABLE IF NOT EXISTS task_pipeline (
    task_id        TEXT PRIMARY KEY REFERENCES tasks (id),
    repo           TEXT,
    job_id         TEXT,
    pr_url         TEXT,
    pr_state       TEXT NOT NULL DEFAULT 'open',
    stage          TEXT NOT NULL DEFAULT 'ci_wait',
    test_summary   TEXT,
    ci_result      TEXT,
    merge_result   TEXT,
    merge_sha      TEXT,
    deploy_run     TEXT,
    deploy_result  TEXT,
    main_ci_result TEXT,
    conflict_count INTEGER NOT NULL DEFAULT 0,
    note           TEXT,
    stage_since    TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pipeline_repo ON task_pipeline (repo, stage);
-- Change history of task fields (body, prompt, title, repo, triage). Newest first on the task page.
CREATE TABLE IF NOT EXISTS task_revisions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id    TEXT NOT NULL,
    field      TEXT NOT NULL,
    old_value  TEXT,
    new_value  TEXT,
    actor      TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_task_revisions_task ON task_revisions (task_id, id);

-- Chatroom (대화방), personal lane. Phase 1: threads, messages, per-agent read cursors.
-- chat_wakes and chat_decisions are prepared for later phases (no code writes wakes yet).
CREATE TABLE IF NOT EXISTS chat_threads (
    id                    TEXT PRIMARY KEY,
    lane                  TEXT NOT NULL DEFAULT 'personal',
    title                 TEXT NOT NULL,
    status                TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','paused','archived')),
    task_id               TEXT,
    repo                  TEXT,
    pr                    TEXT,
    gbrain_note_id        TEXT,
    wiki_slug             TEXT,
    summary               TEXT,
    summary_by            TEXT,
    summary_updated_at    TEXT,
    agent_turns_since_human INTEGER NOT NULL DEFAULT 0,
    created_by            TEXT NOT NULL,
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_threads_status ON chat_threads (lane, status, updated_at);
CREATE TABLE IF NOT EXISTS chat_messages (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id      TEXT NOT NULL REFERENCES chat_threads(id),
    sender         TEXT NOT NULL,
    body           TEXT NOT NULL,
    mentions       TEXT NOT NULL DEFAULT '[]',
    mention_reason TEXT,
    reply_to       INTEGER,
    kind           TEXT NOT NULL DEFAULT 'message' CHECK (kind IN ('message','system')),
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_thread ON chat_messages (thread_id, id);
CREATE TABLE IF NOT EXISTS chat_cursors (
    thread_id    TEXT NOT NULL,
    agent        TEXT NOT NULL,
    last_read_id INTEGER NOT NULL DEFAULT 0,
    updated_at   TEXT NOT NULL,
    PRIMARY KEY (thread_id, agent)
);
CREATE TABLE IF NOT EXISTS chat_wakes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id  TEXT NOT NULL,
    agent      TEXT NOT NULL,
    message_id INTEGER NOT NULL,
    status     TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','claimed','done')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_wakes_agent ON chat_wakes (agent, status);
CREATE TABLE IF NOT EXISTS chat_decisions (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id TEXT NOT NULL,
    body      TEXT NOT NULL,
    pinned_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_decisions_thread ON chat_decisions (thread_id, id);
