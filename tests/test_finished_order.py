"""Done and closed lists sort by finish time (finished_at), newest first."""
import re
import sqlite3

from app import db
from tests.test_mcp_dispatch import LUCY, client, env, hook, mcp  # noqa: F401


def mk(title, created, lane="personal"):
    tid = db.create_task(lane, title)["id"]
    with db.immediate() as c:
        c.execute("UPDATE tasks SET created_at = ? WHERE id = ?", (created, tid))
    return tid


def finish(tid, status, at):
    with db.immediate() as c:
        c.execute("UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?", (status, at, tid))


def titles(client, status, page=1):
    items, _ = db.page_tasks("personal", (status,), page=page)
    return [t["title"] for t in items]


def test_closed_and_done_lists_sort_by_finish_time(client):
    for st in ("closed", "done"):
        a = mk(f"{st}-a", "2026-01-01T00:00:00+00:00")  # created first, finished last
        b = mk(f"{st}-b", "2026-01-02T00:00:00+00:00")
        finish(b, st, "2026-02-01T00:00:00+00:00")
        finish(a, st, "2026-03-01T00:00:00+00:00")
        assert titles(client, st) == [f"{st}-a", f"{st}-b"]
    html = client.get("/personal").text
    assert html.index("closed-a") < html.index("closed-b") and "data-finished" in html


def test_reopen_clears_finished_at(client):
    t = mk("x", "2026-01-01T00:00:00+00:00")
    db.set_task_status(t, "done")
    assert db.get_task(t)["finished_at"]
    db.set_task_status(t, "new")
    assert db.get_task(t)["finished_at"] is None


def test_paging_keeps_order_across_pages(client):
    n = 105
    for i in range(n):
        t = mk(f"t{i:03d}", "2026-01-01T00:00:00+00:00")
        finish(t, "closed", f"2026-02-01T{i // 60:02d}:{i % 60:02d}:00+00:00")
    p1, p2 = titles(client, "closed", 1), titles(client, "closed", 2)
    assert len(p1) == 100 and len(p2) == 5
    assert p1 + p2 == [f"t{i:03d}" for i in range(n - 1, -1, -1)]


def test_mcp_list_uses_finish_order(client):
    a = mk("a", "2026-01-01T00:00:00+00:00")
    b = mk("b", "2026-01-02T00:00:00+00:00")
    finish(b, "done", "2026-02-01T00:00:00+00:00")
    finish(a, "done", "2026-03-01T00:00:00+00:00")
    code, out = mcp(client, LUCY, "list_tasks", status="done")
    assert code == 200 and [t["title"] for t in out] == ["a", "b"]


def test_migration_backfills_old_database(tmp_path, monkeypatch):
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path))
    db.init_db()
    t = db.create_task("personal", "old")["id"]
    o = db.create_task("personal", "open")["id"]
    conn = sqlite3.connect(db.db_path())
    conn.execute("DROP TRIGGER trg_tasks_finished_upd")
    conn.execute("DROP TRIGGER trg_tasks_finished_ins")
    conn.execute("UPDATE tasks SET status = 'closed', updated_at = '2026-05-05T01:02:03+00:00' WHERE id = ?", (t,))
    conn.execute("ALTER TABLE tasks DROP COLUMN finished_at")
    conn.commit()
    conn.close()
    db.init_db()
    db.init_db()  # idempotent
    assert db.get_task(t)["finished_at"] == "2026-05-05T01:02:03+00:00"
    assert db.get_task(o)["finished_at"] is None
