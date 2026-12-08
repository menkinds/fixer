from app import telegram
from tests.test_mcp_dispatch import LARA, LUCY, client, env, hook, make, mcp  # noqa: F401
from tests.test_telegram import CHAT, TOKEN, on, tg  # noqa: F401


def test_report_event_logs_without_telegram(client, tg, on):
    tid = make(client)
    code, ev = mcp(client, LUCY, "report_event", kind="pr_merged", result="ok", repo="menkinds/fixer",
                   pr="https://github.com/menkinds/fixer/pull/27", task_id=tid, note="squash merged")
    assert code == 200 and ev["kind"] == "pr_merged" and ev["day"] == telegram.seoul_today()
    assert tg.calls == []
    page = client.get(f"/events?task={tid}").text
    assert "pull/27" in page and ev["day"] in page


def test_report_event_validation_and_scope(client):
    assert mcp(client, LUCY, "report_event", kind="nope", result="ok")[0] == 400
    assert mcp(client, LUCY, "report_event", kind="ci", result="bad")[0] == 400
    assert mcp(client, LUCY, "report_event", kind="ci", result="ok", task_id="zzz")[0] == 404
    assert mcp(client, LARA, "report_event", kind="ci", result="ok")[0] == 403


def test_secret_in_note_is_scrubbed(client, tg, on):
    code, ev = mcp(client, LUCY, "report_event", kind="other", result="info", note=f"token {TOKEN} leaked")
    assert code == 200 and TOKEN not in ev["note"]


def test_existing_calls_are_logged(client, tg, on):
    tid = make(client)
    assert mcp(client, LUCY, "report_result", id=tid, result="failed", note="boom")[0] == 200
    t2 = make(client, title="Plan")
    mcp(client, LUCY, "update_task", id=t2, triage="")  # status change path
    page = client.get("/events").text
    assert "report_result" in page and "boom" in page
    assert tg.calls == []


def test_events_page_empty(client):
    assert "기록이 없습니다" in client.get("/events").text


def test_api_events_stores_tagged_event_without_telegram(client, tg, on):
    from tests.test_ask_lucy import MOTOKO
    h = {"Authorization": f"Bearer {MOTOKO}"}
    r = client.post("/api/events", json={"result": "ok", "repo": "menkinds/fixer", "note": "✅ done job1",
                                         "tags": ["Claude-Runner", "done", "menkinds/fixer", "done"]}, headers=h)
    assert r.status_code == 201 and r.json()["kind"] == "runner" and r.json()["actor"] == "claude-runner"
    assert r.json()["tags"] == "claude-runner,done,menkinds/fixer"
    assert tg.calls == []
    page = client.get("/events?tag=done").text
    assert "done job1" in page and "#claude-runner" in page
    assert "done job1" not in client.get("/events?tag=failed").text
    assert client.post("/api/events", json={"result": "ok"}).status_code == 401
    assert client.post("/api/events", json={"result": "bad"}, headers=h).status_code == 400
    assert client.post("/api/events", json={"result": "ok", "kind": "ci"}, headers=h).status_code == 400
    assert client.post("/api/events", json={"result": "ok", "task_id": "zzz"}, headers=h).status_code == 404


def test_only_owner_question_goes_to_telegram(client, tg, on):
    assert mcp(client, LUCY, "ask_owner", title="머지해도 될까요?")[0] == 200
    assert len(tg.calls) == 1 and "ask_owner" in tg.calls[0]["body"]["text"]
    mcp(client, LUCY, "report_event", kind="deploy", result="ok")
    assert len(tg.calls) == 1


def _old_events_db(path):
    """Make a database whose events table has no tags column (the live NAS shape)."""
    import sqlite3
    path.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path / "fixer.db")
    conn.executescript(
        "CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, task_id TEXT, repo TEXT,"
        " pr TEXT, result TEXT NOT NULL, note TEXT, actor TEXT NOT NULL, day TEXT NOT NULL, created_at TEXT NOT NULL);"
        "INSERT INTO events (kind, result, note, actor, day, created_at)"
        " VALUES ('deploy', 'ok', 'old row', 'lucy', '2026-01-01', '2026-01-01T00:00:00');")
    conn.commit()
    conn.close()


def test_old_events_table_gets_tags_column(env, tg, on):
    import sqlite3
    from fastapi.testclient import TestClient
    from app import db, events
    from app.app import create_app
    from tests.test_ask_lucy import MOTOKO
    _old_events_db(env)
    with TestClient(create_app()) as c:
        cols = [r[1] for r in sqlite3.connect(db.db_path()).execute("PRAGMA table_info(events)")]
        assert cols.count("tags") == 1
        db.init_db()  # second run must do nothing
        ev = events.record("deploy", "ok", note="new row", tags=["Alpha", "beta"], notify=False)
        assert ev is not None and ev["tags"] == "alpha,beta"
        h = {"Authorization": f"Bearer {MOTOKO}"}
        r = c.post("/api/events", json={"result": "ok", "note": "api row", "tags": ["gamma"]}, headers=h)
        assert r.status_code == 201 and r.json()["tags"] == "gamma"
        notes = [e["note"] for e in events.list_events()]
        assert {"old row", "new row", "api row"} <= set(notes)
        assert [e["note"] for e in events.list_events(tag="alpha")] == ["new row"]
        assert "api row" in c.get("/events?tag=gamma").text and "new row" not in c.get("/events?tag=gamma").text


def test_ask_owner_still_notifies_on_migrated_old_db(env, tg, on):
    from fastapi.testclient import TestClient
    from app import events
    from app.app import create_app
    _old_events_db(env)
    with TestClient(create_app()):
        ev = events.record("ask_owner", "ok", note="머지해도 될까요?")
        assert ev is not None and ev["id"] > 1
        assert len(tg.calls) == 1 and "ask_owner" in tg.calls[0]["body"]["text"]
