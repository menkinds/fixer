from app import telegram
from tests.test_mcp_dispatch import LARA, LUCY, client, env, hook, make, mcp  # noqa: F401
from tests.test_telegram import CHAT, TOKEN, on, tg  # noqa: F401


def test_report_event_sends_one_line_and_logs(client, tg, on):
    tid = make(client)
    code, ev = mcp(client, LUCY, "report_event", kind="pr_merged", result="ok", repo="menkinds/fixer",
                   pr="https://github.com/menkinds/fixer/pull/27", task_id=tid, note="squash merged")
    assert code == 200 and ev["kind"] == "pr_merged" and ev["day"] == telegram.seoul_today()
    assert len(tg.calls) == 1
    text = tg.calls[0]["body"]["text"]
    assert "\n" not in text and "pr_merged OK" in text and "menkinds/fixer" in text
    page = client.get(f"/events?task={tid}").text
    assert "pull/27" in page and ev["day"] in page


def test_report_event_validation_and_scope(client):
    assert mcp(client, LUCY, "report_event", kind="nope", result="ok")[0] == 400
    assert mcp(client, LUCY, "report_event", kind="ci", result="bad")[0] == 400
    assert mcp(client, LUCY, "report_event", kind="ci", result="ok", task_id="zzz")[0] == 404
    assert mcp(client, LARA, "report_event", kind="ci", result="ok")[0] == 403


def test_secret_in_note_is_scrubbed(client, tg, on):
    code, ev = mcp(client, LUCY, "report_event", kind="other", result="info", note=f"token {TOKEN} leaked")
    assert code == 200 and TOKEN not in ev["note"] and TOKEN not in tg.calls[0]["body"]["text"]


def test_existing_calls_are_logged(client, tg, on):
    tid = make(client)
    assert mcp(client, LUCY, "report_result", id=tid, result="failed", note="boom")[0] == 200
    t2 = make(client, title="Plan")
    mcp(client, LUCY, "update_task", id=t2, triage="")  # status change path
    page = client.get("/events").text
    assert "report_result" in page and "boom" in page
    assert len(tg.calls) >= 1 and "report_result FAIL" in tg.calls[0]["body"]["text"]


def test_events_page_empty(client):
    assert "기록이 없습니다" in client.get("/events").text
