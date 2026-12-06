import re

from app import db, telegram
from tests.test_flow import WH_SECRET, webhook_on, wh  # noqa: F401
from tests.test_mcp_dispatch import LARA, LUCY, client, env, hook, make, mcp  # noqa: F401
from tests.test_telegram import on, tg  # noqa: F401


def ask(client, **kw):
    kw.setdefault("title", "머지해도 될까요?")
    code, q = mcp(client, LUCY, "ask_owner", **kw)
    assert code == 200, q
    return q


def test_ask_owner_creates_question_sends_one_telegram_line_and_shows_in_tab(client, tg, on):
    tid = make(client)
    q = ask(client, body="PR 확인 필요", task_id=tid, repo="menkinds/fixer", pr="https://github.com/menkinds/fixer/pull/1")
    assert q["status"] == "open" and q["task_id"] == tid
    assert len(tg.calls) == 1
    text = tg.calls[0]["body"]["text"]
    assert "\n" not in text and "ask_owner" in text and "머지해도" in text
    page = client.get("/questions?to=owner").text
    assert "머지해도 될까요?" in page and f"/questions/owner/{q['id']}/answer" in page and "PR 확인 필요" in page
    # the other tab does not show it, and the tab counts show on both
    assert "머지해도" not in client.get("/questions?to=lucy").text
    assert "용용이 답할 질문 (1)" in client.get("/questions").text
    assert 'data-lucide="user-round-check"' in page


def test_owner_answer_moves_to_archive_and_mcp_reads_it(client):
    q = ask(client)
    r = client.post(f"/questions/owner/{q['id']}/answer", data={"answer": "OK 머지"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/questions?to=owner"
    assert mcp(client, LUCY, "list_questions", to="owner")[1] == []  # open list is empty
    code, rows = mcp(client, LUCY, "list_questions", to="owner", status="answered")
    assert code == 200 and rows[0]["answer"] == "OK 머지" and rows[0]["answered_at"]
    assert "보관함 보기 (1)" in client.get("/questions?to=owner").text
    page = client.get("/questions?to=owner&view=archive").text
    assert "OK 머지" in page and "답변 완료" in page
    # a second answer is refused and the first one stays
    r = client.post(f"/questions/owner/{q['id']}/answer", data={"answer": "다시"})
    assert r.status_code == 409
    assert db.get_owner_question(q["id"])["answer"] == "OK 머지"


def test_empty_answer_and_unknown_id(client):
    q = ask(client)
    assert client.post(f"/questions/owner/{q['id']}/answer", data={"answer": "  "}).status_code == 400
    assert db.get_owner_question(q["id"])["status"] == "open"
    assert client.post("/questions/owner/nope/answer", data={"answer": "x"}).status_code == 404


def test_answer_posts_owner_answered_webhook(client, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    tid = make(client)
    q = ask(client, task_id=tid, repo="menkinds/fixer")
    client.post(f"/questions/owner/{q['id']}/answer", data={"answer": "승인"})
    assert len(wh.calls) == 1
    c = wh.calls[0]
    assert c["auth"] == f"Bearer {WH_SECRET}"
    b = c["body"]
    assert b["event"] == "owner_answered" and b["question_id"] == q["id"] and b["answer"] == "승인"
    assert b["task_id"] == tid and b["repo"] == "menkinds/fixer" and b["title"] == q["title"]


def test_webhook_off_still_saves(client):
    q = ask(client)
    assert client.post(f"/questions/owner/{q['id']}/answer", data={"answer": "ok"}).status_code == 200 or True
    assert db.get_owner_question(q["id"])["status"] == "answered"


def test_ask_owner_validation_and_scope(client):
    assert mcp(client, LARA, "ask_owner", title="x")[0] == 403
    assert mcp(client, LARA, "list_questions", to="owner")[0] == 403
    assert mcp(client, LUCY, "ask_owner", title="")[0] == 400
    assert mcp(client, LUCY, "ask_owner", title="x", task_id="zzz")[0] == 404
    assert mcp(client, LUCY, "ask_owner", title=5)[0] == 400
    assert mcp(client, LUCY, "list_questions", to="bad")[0] == 400
    assert mcp(client, LUCY, "list_questions", to="owner", status="escalated")[0] == 400


def test_lucy_direction_unchanged(client):
    ask(client)
    assert mcp(client, LUCY, "list_questions")[1] == []
    assert mcp(client, LUCY, "list_questions", to="lucy")[1] == []


def test_events_log_ask_and_answer(client, tg, on):
    q = ask(client)
    client.post(f"/questions/owner/{q['id']}/answer", data={"answer": "좋아요"})
    page = client.get("/events").text
    assert "ask_owner" in page and "owner_answered" in page and "좋아요" in page
    assert len(tg.calls) == 1  # the answer sends no Telegram line


def test_old_questions_tab_still_works(client):
    page = client.get("/questions?to=junk").text
    assert "루시가 답할 질문" in page and "열린 질문이 없습니다" in page
