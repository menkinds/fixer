import sqlite3

from app import db
from tests.test_mcp_dispatch import client, env, hook, make  # noqa: F401

KEEP = "edff030628c841a096330af1c7145575"


def con(env):
    c = sqlite3.connect(env / "fixer.db")
    c.row_factory = sqlite3.Row
    return c


def row(env, tid):
    return con(env).execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()


def test_personal_archived_closed_company_closed_keep_untouched(client, env):
    p = make(client, title="개인 보관", body="본문")
    comp = make(client, lane="company", title="회사 보관")
    other = make(client, title="그대로")
    c = con(env)
    c.execute("UPDATE tasks SET status='archived', pr_url='https://x/pull/1', created_at='2026-01-02T00:00:00Z',"
              " updated_at='2026-01-02T00:00:00Z' WHERE id IN (?, ?)", (p, comp))
    c.execute("INSERT INTO tasks (id, lane, title, status, created_at, updated_at) VALUES (?, 'personal', '제외', 'archived',"
              " '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')", (KEEP,))
    c.commit()
    before = dict(row(env, p))
    db.run_startup_migrations()
    after = row(env, p)
    assert after["status"] == "closed" and after["updated_at"] != before["updated_at"]
    for k in ("title", "body", "created_at", "pr_url", "lane"):
        assert after[k] == before[k]
    assert row(env, comp)["status"] == "closed"
    assert row(env, comp)["title"] == "회사 보관" and row(env, comp)["lane"] == "company"
    assert row(env, KEEP)["status"] == "archived"
    assert row(env, other)["status"] == "new"
    n = con(env).execute("SELECT COUNT(*) FROM events WHERE note LIKE '보관 작업 2건%'").fetchone()[0]
    assert n == 1


def test_second_run_changes_nothing(client, env):
    p = make(client, title="개인 보관")
    c = con(env)
    c.execute("UPDATE tasks SET status='archived' WHERE id=?", (p,))
    c.commit()
    assert db.migrate_archived_to_closed() == 1
    stamp = row(env, p)["updated_at"]
    assert db.migrate_archived_to_closed() == 0
    db.run_startup_migrations()
    assert row(env, p)["updated_at"] == stamp
    assert con(env).execute("SELECT COUNT(*) FROM events WHERE note LIKE '보관 작업%'").fetchone()[0] == 0


def test_lane_page_works_with_empty_archive(client, env):
    make(client, title="a")
    r = client.get("/personal")
    assert r.status_code == 200 and "sec-archived" not in r.text
