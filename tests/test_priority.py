"""Task priority: stored values, migration, send order, UI, MCP."""
import sqlite3

from app import db, events, tachikoma
from tests.test_mcp_dispatch import LARA, LUCY, MOTOKO, client, env, hook, make, mcp  # noqa: F401


def order_pass(monkeypatch, env_):
    """Run one pass with a fake sender. Return the ids in send order."""
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    monkeypatch.setenv("FIXER_MAX_CONCURRENT", "5")
    sent = []

    def fake(task):
        sent.append(task["id"])
        db.set_dispatch(task["id"], "sent", "fake")
        return True

    monkeypatch.setattr(tachikoma, "send_personal", fake)
    tachikoma.run_pass()
    return sent


def test_old_database_gets_priority_column_and_reads_normal(tmp_path, monkeypatch):
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path))
    db.init_db()
    tid = db.create_task("personal", "old", triage="now")["id"]
    conn = sqlite3.connect(db.db_path())
    conn.execute("ALTER TABLE tasks DROP COLUMN priority")  # make it look like an old database
    conn.commit()
    conn.close()
    db.init_db()
    db.init_db()  # idempotent
    conn = sqlite3.connect(db.db_path())
    assert "priority" in {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}
    assert conn.execute("SELECT priority FROM tasks WHERE id = ?", (tid,)).fetchone()[0] is None
    conn.close()
    assert db.get_task(tid)["priority"] == "normal"


def test_norm_priority():
    assert db.norm_priority(None) == "normal" and db.norm_priority("") == "normal"
    assert db.norm_priority("top") == "top"
    try:
        db.norm_priority("urgent")
    except db.TaskError as e:
        assert e.code == 400 and "priority" in e.message
    else:
        raise AssertionError


def test_send_order_top_normal_low(client, env, monkeypatch):
    a = make(client, title="A")
    b = make(client, title="B", priority="top")
    c = make(client, title="C", priority="low")
    d = make(client, title="D")
    assert order_pass(monkeypatch, env) == [b, a, d, c]


def test_limit_return_goes_in_priority_order(client, env, monkeypatch):
    old = make(client, title="old normal")
    top = make(client, title="top", priority="top")
    for t in (old, top):
        db.set_dispatch(t, "waiting_limit", "limit")
        with db.immediate() as c:
            c.execute("UPDATE tasks SET job_id = 'j', next_attempt_at = '2000-01-01T00:00:00+00:00' WHERE id = ?", (t,))
    assert order_pass(monkeypatch, env) == [top, old]


def test_running_job_not_touched_and_repo_rule_holds(client, env, monkeypatch):
    run = make(client, title="running")
    with db.immediate() as c:
        c.execute("UPDATE tasks SET status = 'running', job_id = 'j1', dispatch_status = 'sent', claimed_by = 'lara'"
                  " WHERE id = ?", (run,))
    before = db.get_task(run)
    make(client, title="n")
    make(client, title="t", priority="top")
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    from app import automerge
    monkeypatch.setattr(automerge, "repo_blocker", lambda t: "repo busy")
    sent = []
    monkeypatch.setattr(tachikoma, "send_personal", lambda t: sent.append(t["id"]) or True)
    tachikoma.run_pass()
    assert sent == [] and db.get_task(run) == before


def test_company_lane_kept_apart(client, env):
    make(client, lane="company", title="c", priority="top")
    assert [t["title"] for t in db.list_eligible("personal")] == []
    assert [t["title"] for t in db.list_eligible("company")] == ["c"]


def test_dispatch_event_has_mark(env):
    db.init_db()
    tachikoma._dispatch_event({"id": "x", "priority": "top", "repo": None}, "dispatched", "info", "sent")
    tachikoma._dispatch_event({"id": "y", "priority": "normal", "repo": None}, "dispatched", "info", "sent")
    assert events.list_events("x")[0]["note"].startswith("[최우선] ")
    assert not events.list_events("y")[0]["note"].startswith("[최우선]")


def test_mcp_create_update_list(client):
    code, t = mcp(client, LUCY, "create_task", lane="personal", title="p")
    assert code == 200 and t["priority"] == "normal"
    code, t2 = mcp(client, LUCY, "create_task", lane="personal", title="q", priority="top")
    assert t2["priority"] == "top"
    code, upd = mcp(client, LUCY, "update_task", id=t["id"], priority="low")  # no body needed
    assert code == 200 and upd["priority"] == "low"
    assert mcp(client, LUCY, "update_task", id=t["id"], priority="bad")[0] == 400
    code, lst = mcp(client, LUCY, "list_tasks", priority="top")
    assert [x["id"] for x in lst] == [t2["id"]]
    assert all("priority" in x for x in mcp(client, LUCY, "list_tasks")[1])
    assert mcp(client, LUCY, "get_task", id=t["id"])[1]["priority"] == "low"
    hist = mcp(client, LUCY, "get_task_history", id=t["id"])[1]["revisions"]
    assert any(r["field"] == "priority" and r["new_value"] == "low" for r in hist)


def test_hermes_cannot_set_priority(client, monkeypatch):
    from tests.test_hermes import HERMES
    monkeypatch.setenv("FIXER_HERMES_TOKEN", HERMES)
    assert mcp(client, HERMES, "create_task", lane="personal", title="h", priority="top")[0] == 403
    code, t = mcp(client, HERMES, "create_task", lane="personal", title="h")
    assert code == 200 and t["priority"] == "normal"


def test_old_api_clients_still_work(client):
    r = client.post("/api/tasks", headers={"Authorization": f"Bearer {LUCY}"},
                    json={"lane": "personal", "title": "old", "triage": "now"})
    assert r.status_code == 201 and r.json()["priority"] == "normal"
    r = client.patch(f"/api/tasks/{r.json()['id']}", headers={"Authorization": f"Bearer {LUCY}"},
                     json={"priority": "top"})
    assert r.json()["priority"] == "top"


def test_ui_form_task_page_quick_change(client):
    page = client.get("/personal/new").text
    assert 'name="priority"' in page and "최우선" in page
    r = client.post("/personal/tasks", data={"title": "ui", "priority": "top"}, follow_redirects=False)
    assert r.status_code == 303
    tid = [t for t in db.list_tasks("personal") if t["title"] == "ui"][0]["id"]
    assert db.get_task(tid)["priority"] == "top"
    assert 'data-lucide="flame"' in client.get("/inbox").text
    assert "우선순위: 최우선" in client.get(f"/personal/tasks/{tid}").text
    body_before = db.get_task(tid)["body"]
    r = client.post(f"/personal/tasks/{tid}/priority", data={"priority": "low", "next": "/inbox?l=personal"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/inbox?l=personal"
    t = db.get_task(tid)
    assert t["priority"] == "low" and t["body"] == body_before
    assert 'data-lucide="arrow-down"' in client.get("/inbox").text
    r = client.post(f"/personal/tasks/{tid}/priority", data={"priority": "low", "next": "//evil.example"},
                    follow_redirects=False)
    assert r.headers["location"] == f"/personal/tasks/{tid}"
    assert client.post(f"/personal/tasks/{tid}/priority", data={"priority": "zzz"}).status_code == 400
    assert client.post("/personal/tasks", data={"title": "x", "priority": "zzz"}).status_code == 400


def test_inbox_filter_sort_and_paging(client):
    for i in range(105):
        db.create_task("personal", f"n{i}", triage="now")
    db.create_task("personal", "TOP", triage="now", priority="top")
    db.create_task("personal", "LOW", triage="now", priority="low")
    page = client.get("/inbox?pri=top").text
    assert "TOP" in page and "n1<" not in page.replace(" ", "")
    rows, info = db.page_tasks("personal", ("new",), page=1, sort="priority")
    assert rows[0]["title"] == "TOP" and rows[-1]["title"] != "LOW" and info["pages"] == 2
    rows2, _ = db.page_tasks("personal", ("new",), page=2, sort="priority")
    assert rows2[-1]["title"] == "LOW"
    assert info["total"] == 107
    assert "sort=priority" in client.get("/inbox?sort=priority&page_inbox=2").text  # pager keeps sort


def test_inbox_icon_only_summary_and_no_priority_filter(client):
    db.create_task("personal", "x", triage="now")
    page = client.get("/inbox").text
    assert "모든 우선순위" not in page and "우선순위 필터" not in page
    assert 'aria-label="대기' in page and "> 대기 <b>" not in page
    assert "sort=priority" in page


def test_list_start_stop_button_switches_now_and_prep(client):
    tid = db.create_task("personal", "toggle", triage="now")["id"]
    page = client.get("/inbox").text
    assert f"/personal/tasks/{tid}/triage-toggle" in page
    assert 'data-run-toggle="now" class="on"' in page and 'data-run-toggle="prep" class=""' in page
    assert ">시작<" not in page and ">멈춤<" not in page  # icon only; the label is in aria-label/title
    r = client.post(f"/personal/tasks/{tid}/triage-toggle", data={"to": "prep", "next": "/inbox"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/inbox"
    t = db.get_task(tid)
    assert t["triage"] == "prep" and t["status"] == "prep"
    page = client.get("/inbox").text
    assert 'data-run-toggle="prep" class="on"' in page and 'data-run-toggle="now" class=""' in page
    client.post(f"/personal/tasks/{tid}/triage-toggle", data={"to": "now"}, follow_redirects=False)
    t = db.get_task(tid)
    assert t["triage"] == "now" and t["status"] == "new"
    assert client.post(f"/personal/tasks/{tid}/triage-toggle", data={"to": "later"}).status_code == 400
    db.update_task(tid, {"triage": "now"})
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status = 'running' WHERE id = ?", (tid,))
    assert client.post(f"/personal/tasks/{tid}/triage-toggle", data={"to": "prep"}).status_code == 409
    assert 'data-run-toggle' not in client.get("/inbox").text


def test_inbox_scripts_are_outside_title_and_cards_have_task_id(client):
    tid = db.create_task("personal", "in place", triage="now")["id"]
    page = client.get("/inbox").text
    title = page.split("<title>", 1)[1].split("</title>", 1)[0]
    assert "<" not in title  # a <script>/<style> inside <title> is plain text and never runs
    assert f'data-task="{tid}"' in page and "card-acts" in page
