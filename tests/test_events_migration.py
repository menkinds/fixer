import sqlite3

from app import db, events

OLD_EVENTS = """
CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, task_id TEXT, repo TEXT, pr TEXT,
    result TEXT NOT NULL, note TEXT, actor TEXT NOT NULL, day TEXT NOT NULL, created_at TEXT NOT NULL
);
"""


def _cols():
    conn = sqlite3.connect(db.db_path())
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(events)")}
    finally:
        conn.close()


def test_old_events_table_gets_tags_column(tmp_path, monkeypatch):
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path))
    conn = sqlite3.connect(db.db_path())
    conn.executescript(OLD_EVENTS)
    conn.execute("INSERT INTO events (kind, result, actor, day, created_at) VALUES ('other','ok','lucy','2026-01-01','t')")
    conn.commit()
    conn.close()
    assert "tags" not in _cols()
    db.init_db()
    db.init_db()  # idempotent
    assert "tags" in _cols()
    ev = events.record("other", "info", note="after migration", tags=["claude-runner"], notify=False)
    assert ev is not None and ev["tags"] == "claude-runner"
    assert events.count_events() == 2  # old row kept
