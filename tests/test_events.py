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
