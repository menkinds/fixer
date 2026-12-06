import sqlite3

from app import db
from tests.test_mcp_dispatch import client, env, hook, make  # noqa: F401

KEEP = "edff030628c841a096330af1c7145575"


def con(env):
    c = sqlite3.connect(env / "fixer.db")
    c.row_factory = sqlite3.Row
    return c


def setup(client, env):
    open_t = make(client, title="[확인] 열린 것", body="본문1", repo="menkinds/fixer")
    done_t = make(client, title="[확인] 끝난 것")
    arch_t = make(client, title="[확인] 보관된 것")
    other = make(client, title="일반 작업")
    comp = make(client, lane="company", title="[확인] 회사 것")
    c = con(env)
    c.execute("UPDATE tasks SET status='done' WHERE id=?", (done_t,))
    c.execute("UPDATE tasks SET status='archived' WHERE id=?", (arch_t,))
    c.execute("UPDATE tasks SET pr_url='https://x/pull/1', created_at='2026-01-02T03:04:05Z' WHERE id=?", (open_t,))
    c.execute("INSERT INTO tasks (id, lane, title, status, created_at, updated_at) VALUES (?, 'personal', '[확인] 제외', 'new',"
              " '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')", (KEEP,))
    c.commit()
    c.close()
    return open_t, done_t, arch_t, other, comp


def events_n(env):
    return con(env).execute("SELECT COUNT(*) FROM events WHERE note LIKE '[확인] 작업%'").fetchone()[0]


def test_maps_status_and_fields_and_deletes_tasks(client, env):
    open_t, done_t, arch_t, other, comp = setup(client, env)
    res = db.run_startup_migrations()
    assert res == {"opened": 1, "closed": 2, "total": 3}
    c = con(env)
    qs = {r["title"]: r for r in c.execute("SELECT * FROM owner_questions")}
    o = qs["[확인] 열린 것"]
    assert (o["status"], o["body"], o["repo"], o["pr"], o["task_id"]) == ("open", "본문1", "menkinds/fixer", "https://x/pull/1", None)
    assert o["created_at"] == "2026-01-02T03:04:05Z" and o["source_task_id"] == open_t
    for t in ("[확인] 끝난 것", "[확인] 보관된 것"):
        assert qs[t]["status"] == "answered" and not qs[t]["answer"]
    for tid in (open_t, done_t, arch_t):
        assert c.execute("SELECT 1 FROM tasks WHERE id=?", (tid,)).fetchone() is None


def test_excluded_and_company_and_other_untouched(client, env):
    _, _, _, other, comp = setup(client, env)
    db.run_startup_migrations()
    c = con(env)
    for tid in (KEEP, other, comp):
        assert c.execute("SELECT 1 FROM tasks WHERE id=?", (tid,)).fetchone() is not None
    assert c.execute("SELECT COUNT(*) FROM owner_questions WHERE title LIKE '%회사%' OR title LIKE '%제외%'").fetchone()[0] == 0


def test_second_run_moves_nothing_and_record_written_once(client, env):
    setup(client, env)
    db.run_startup_migrations()
    assert db.run_startup_migrations()["total"] == 0
    c = con(env)
    assert c.execute("SELECT COUNT(*) FROM owner_questions").fetchone()[0] == 3
    assert events_n(env) == 1
    note = c.execute("SELECT note FROM events WHERE note LIKE '[확인] 작업%'").fetchone()[0]
    assert "3건" in note and "열린 1건" in note and "보관 2건" in note


def test_skips_task_that_already_has_row_and_no_record_at_zero(client, env):
    open_t, *_ = setup(client, env)
    c = con(env)
    c.execute("INSERT INTO owner_questions (id, title, created_at, source_task_id) VALUES ('x','t','2026-01-01T00:00:00Z',?)", (open_t,))
    c.commit()
    db.run_startup_migrations()
    assert con(env).execute("SELECT COUNT(*) FROM owner_questions WHERE source_task_id=?", (open_t,)).fetchone()[0] == 1
    db.run_startup_migrations()
    assert events_n(env) == 1


def test_no_record_when_nothing_to_move(client, env):
    make(client, title="일반")
    assert db.run_startup_migrations()["total"] == 0
    assert events_n(env) == 0
