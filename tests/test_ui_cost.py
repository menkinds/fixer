"""Page cost: badge counts in SQL, light inbox rows, count-only queries."""
import pytest
from fastapi.testclient import TestClient

from app import db, ui
from app.app import create_app
from tests.test_mcp_dispatch import env, hook  # noqa: F401

LONG = "p" * 20000


@pytest.fixture
def client(env):  # noqa: F811
    return TestClient(create_app())


@pytest.fixture
def sql(monkeypatch):
    """Every statement run through db.connect while the fixture is active."""
    log = []
    real = db.connect

    def traced():
        conn = real()
        conn.set_trace_callback(log.append)
        return conn

    monkeypatch.setattr(db, "connect", traced)
    return log


def _q(conn, i, task_id, lane, route, status="open"):
    conn.execute("INSERT INTO questions (id, task_id, text, agent, lane, created_at, status, route_to)"
                 " VALUES (?, ?, 'q?', 'lara', ?, '2026-01-01T00:00:00+00:00', ?, ?)", (i, task_id, lane, status, route))


def seed_mixed():
    p = db.create_task("personal", "p task")["id"]
    c = db.create_task("company", "c task")["id"]
    db.create_task("personal", "owner p", owner_only=True)
    db.create_task("company", "owner c", owner_only=True)
    done = db.create_task("company", "owner done", owner_only=True)["id"]
    conn = db.connect()
    conn.execute("UPDATE tasks SET status = 'done' WHERE id = ?", (done,))
    n = 0
    for tid, lane in ((p, None), (c, None), (None, "personal"), (None, "company"), (None, None), (p, "company")):
        for route in (None, "hermes", "muse", "lucy"):
            n += 1
            _q(conn, f"q{n}", tid, lane, route)
    _q(conn, "qa", p, None, None, "answered")
    for i, (tid, st) in enumerate(((p, "open"), (c, "open"), (None, "open"), (c, "answered"), (None, "withdrawn"))):
        conn.execute("INSERT INTO owner_questions (id, task_id, title, created_at, status) VALUES (?, ?, 't', "
                     "'2026-01-01T00:00:00+00:00', ?)", (f"o{i}", tid, st))
    conn.commit()
    conn.close()


def old_badge_count(lane):
    def keep(q):
        if lane == "company":
            return q.get("lane") == "company"
        if lane == "personal":
            return q.get("lane") != "company"
        return True
    return (sum(1 for q in db.list_questions("open") if keep(q)) + sum(1 for q in db.list_owner_questions("open") if keep(q))
            + sum(1 for q in db.list_owner_tasks() if keep(q)))


@pytest.mark.parametrize("lane", [None, "personal", "company"])
def test_badge_count_equals_old_python_count(env, lane):  # noqa: F811
    seed_mixed()
    assert old_badge_count(lane) > 0
    assert db.count_open_badge(lane) == old_badge_count(lane)


def test_badge_runs_only_count_queries(env, sql):  # noqa: F811
    seed_mixed()
    sql.clear()
    for lane in (None, "personal", "company"):
        sql.clear()
        ui.open_question_badge(lane)
        stmts = [s for s in sql if s.strip().upper().startswith(("SELECT", "INSERT", "UPDATE"))]
        assert 1 <= len(stmts) <= 3 and all(s.lstrip().startswith("SELECT COUNT") for s in stmts)


def seed_long(n=30):
    for i in range(n):
        db.create_task("personal" if i % 2 else "company", f"task {i}", body="b" * 500, prompt=LONG[:8000])
    conn = db.connect()
    conn.execute("UPDATE tasks SET sent_prompt = ?, job_result = ?, result_note = ?", (LONG, LONG, "n" * 500))
    conn.commit()
    conn.close()


def test_inbox_reads_no_long_columns(client, sql):
    seed_long()
    sql.clear()
    r = client.get("/inbox")
    assert r.status_code == 200 and "task 3" in r.text
    task_selects = [s for s in sql if "FROM tasks" in s and s.lstrip().startswith("SELECT") and "COUNT(" not in s]
    assert task_selects
    for s in task_selects:
        head = s.split(" FROM ")[0]
        assert "*" not in head
        cols = {c.strip() for c in head.replace("SELECT", "").split(",")}
        assert not cols & {"prompt", "sent_prompt", "body", "job_result", "result_note"}


def test_light_rows_render_same_html_as_full_rows(client, monkeypatch):
    seed_long(12)
    db.create_task("company", "waits", owner_only=False)
    conn = db.connect()
    conn.execute("UPDATE tasks SET status = 'escalated', dispatch_note = 'HTTPError 413 too large', retry_count = 2"
                 " WHERE title = 'task 4'")
    conn.execute("UPDATE tasks SET dispatch_status = 'waiting_repo', dispatch_note = 'wait', priority = 'top' WHERE title = 'task 5'")
    conn.commit()
    conn.close()
    light = client.get("/inbox").text
    real = db.page_tasks
    monkeypatch.setattr(db, "page_tasks", lambda *a, **k: real(*a, **{**k, "light": False}))
    monkeypatch.setattr(ui.db, "page_tasks", db.page_tasks)
    full = client.get("/inbox").text
    assert light == full and "413" in light


def test_questions_page_counts_use_select_count(client, sql, env):  # noqa: F811
    seed_mixed()
    for to in ("owner", "lucy", "hermes", "muse"):
        sql.clear()
        assert client.get(f"/questions?to={to}").status_code == 200
        for s in sql:
            if s.lstrip().startswith("SELECT") and "FROM questions" in s and "owner_questions" not in s and "LIMIT" not in s:
                assert s.lstrip().startswith("SELECT COUNT"), s
        # the only statements that return question rows carry LIMIT (the page itself)
        rows = [s for s in sql if s.lstrip().startswith("SELECT") and "COUNT(" not in s and "questions" in s]
        assert all("LIMIT" in s or "WHERE q.id" in s or "WHERE id" in s for s in rows), rows
