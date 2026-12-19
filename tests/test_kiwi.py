"""Pickle Kiwi: an MCP-only agent with a tiny tool list, a public /agent-pending counter, and Lucy <-> Kiwi questions."""

import pytest

from app import db, oauth
from tests.test_flow import WH_SECRET, webhook_on, wh  # noqa: F401
from tests.test_mcp_dispatch import LUCY, LARA, client, env, hook, mcp  # noqa: F401


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FIXER_PENDING_PUBLIC_AGENTS", "muse,kiwi")
    monkeypatch.setenv("FIXER_PENDING_KEYS", "lucy:fake-lucy-key,hermes:fake-hermes-key")


@pytest.fixture()
def KIWI(client):
    return oauth.issue_key("kiwi", "kiwi", ("personal",), "write", 30)


def pend(client, agent="kiwi", **kw):
    return client.get("/agent-pending", params={"agent": agent}, **kw)


def lucy_asks_kiwi(client, title="위키에 있나요?"):
    code, q = mcp(client, LUCY, "ask_kiwi", title=title, body="자세히")
    assert code == 200
    return q


def test_pending_public_and_changes(client, KIWI):
    r = pend(client)
    assert r.status_code == 200 and {k: r.json()[k] for k in ("agent", "open", "latest_id_hash")} == {"agent": "kiwi", "open": 0, "latest_id_hash": ""}
    q = lucy_asks_kiwi(client)
    one = pend(client).json()
    assert one["open"] == 1 and len(one["latest_id_hash"]) == 8 and set(one) == {"agent", "open", "latest_id_hash", "chat_unread", "chat_hash", "chat_latest_thread_id"}
    q2 = lucy_asks_kiwi(client, "둘째")
    two = pend(client).json()
    assert two["open"] == 2 and two["latest_id_hash"] != one["latest_id_hash"]
    assert mcp(client, KIWI, "answer_question", id=q["id"], action="close", answer="네")[0] == 200
    assert mcp(client, KIWI, "answer_question", id=q2["id"], action="close", answer="아니오")[0] == 200
    assert pend(client).json()["open"] == 0
    # not counted for muse or lucy
    assert pend(client, "muse").json()["open"] == 0
    assert pend(client, "lucy", headers={"Authorization": "Bearer fake-lucy-key"}).json()["open"] == 0


def test_pending_hermes_lucy_still_need_key(client):
    assert pend(client, "lucy").status_code == 401
    assert pend(client, "hermes").status_code == 401


def test_kiwi_allowed_tools_only(client, KIWI):
    assert mcp(client, KIWI, "list_questions")[0] == 200
    assert mcp(client, KIWI, "ask_lucy", title="질문")[0] == 200
    assert mcp(client, KIWI, "report_event", kind="question_answered", result="ok")[0] == 200
    assert mcp(client, KIWI, "report_event", kind="deploy", result="ok")[0] == 403
    for tool, args in (("create_task", {"title": "x", "lane": "personal"}), ("update_task", {"id": "x"}),
                       ("close_task", {"id": "x", "status": "done"}), ("ask_owner", {"title": "x"}),
                       ("escalate_to_lucy", {"id": "x", "note": "n"}), ("escalate_to_muse", {"id": "x", "note": "n"}),
                       ("withdraw_owner_question", {"id": "x"}), ("report_usage", {}), ("set_ops_rules", {"text": "x"}),
                       ("ask_kiwi", {"title": "x"}), ("list_tasks", {})):
        assert mcp(client, KIWI, tool, **args)[0] == 403, tool
    # an issued key is never valid on /api/ (OAuth-style tokens are MCP only; /api answers 401, mcp_only legacy tokens 403)
    assert client.get("/api/tasks", headers={"Authorization": f"Bearer {KIWI}"}).status_code in (401, 403)


def test_kiwi_list_questions_scope(client, KIWI):
    q = lucy_asks_kiwi(client)
    mcp(client, LARA, "ask_lucy", title="루시 질문")
    code, rows = mcp(client, KIWI, "list_questions")
    assert code == 200 and [r["id"] for r in rows] == [q["id"]]
    assert mcp(client, KIWI, "list_questions", to="kiwi", status="open")[0] == 200
    for to in ("lucy", "owner"):
        assert mcp(client, KIWI, "list_questions", to=to)[0] == 403


def test_kiwi_answer_rules(client, KIWI):
    q = lucy_asks_kiwi(client)
    _, other = mcp(client, LARA, "ask_lucy", title="루시 질문")
    assert mcp(client, KIWI, "answer_question", id=other["id"], action="close", answer="x")[0] == 403
    for action in ("escalate", "follow_up"):
        assert mcp(client, KIWI, "answer_question", id=q["id"], action=action, answer="x")[0] == 403
    assert mcp(client, KIWI, "answer_question", id=q["id"], action="close")[0] == 400  # answer required
    assert mcp(client, KIWI, "answer_question", id=q["id"], action="close", answer="답")[0] == 200
    assert mcp(client, KIWI, "answer_question", id=q["id"], action="close", answer="again")[0] == 409
    assert db.get_question(other["id"])["status"] == "open"


def test_ask_kiwi_lucy_only_and_listing(client, KIWI):
    assert mcp(client, LARA, "ask_kiwi", title="x")[0] == 403
    assert mcp(client, KIWI, "ask_kiwi", title="x")[0] == 403
    q = lucy_asks_kiwi(client)
    assert q["route_to"] == "kiwi" and q["lane"] == "personal" and q["agent"] == "lucy"
    assert [r["id"] for r in mcp(client, LUCY, "list_questions", to="kiwi")[1]] == [q["id"]]
    mcp(client, KIWI, "answer_question", id=q["id"], action="close", answer="네, 있습니다")
    rows = mcp(client, LUCY, "list_questions", to="kiwi", status="answered")[1]
    assert rows[0]["answer"] == "네, 있습니다"
    assert mcp(client, LARA, "list_questions", to="kiwi")[0] == 403


def test_kiwi_questions_stay_out_of_lucy_flow(client, KIWI):
    q = lucy_asks_kiwi(client)
    assert mcp(client, LUCY, "list_questions")[1] == []
    assert mcp(client, LUCY, "list_questions", to="lucy")[1] == []
    assert q["id"] not in client.get("/questions?to=lucy").text and "위키에 있나요?" not in client.get("/questions?to=lucy").text
    assert db.lucy_timed_out("9999-01-01T00:00:00") == []
    # hermes / muse cannot answer it
    assert mcp(client, LUCY, "answer_question", id=q["id"], action="escalate")[0] == 400


def test_kiwi_ask_lucy_direct_even_with_routing(client, KIWI, wh, monkeypatch):  # noqa: F811
    webhook_on(monkeypatch, wh)
    monkeypatch.setenv("FIXER_QUESTION_ROUTE", "hermes")
    monkeypatch.setenv("FIXER_HERMES_WEBHOOK_URL", "http://127.0.0.1:9/hermes")
    monkeypatch.setenv("FIXER_HERMES_WEBHOOK_SECRET", "s")
    monkeypatch.setenv("FIXER_MIU_FIRST_EVENTS", "1")
    sent = []
    monkeypatch.setattr("app.question_route._post_hermes", lambda q, *a: sent.append(q["id"]) or True)
    code, q = mcp(client, KIWI, "ask_lucy", title="루시에게 질문")
    assert code == 200 and q["route_to"] == "lucy" and q["agent"] == "kiwi" and sent == []
    assert len(wh.calls) == 1 and wh.calls[0]["body"]["event"] == "question_asked"
    assert "first" not in wh.calls[0]["body"]


def test_kiwi_answer_wakes_lucy_once(client, KIWI, wh, monkeypatch):  # noqa: F811
    q = lucy_asks_kiwi(client)
    webhook_on(monkeypatch, wh)
    monkeypatch.setenv("FIXER_MIU_FIRST_EVENTS", "1")
    assert mcp(client, KIWI, "answer_question", id=q["id"], action="close", answer="답")[0] == 200
    assert len(wh.calls) == 1
    b = wh.calls[0]["body"]
    assert b["event"] == "question_asked" and b["question_id"] == q["id"] and b["answered_by"] == "kiwi"
    assert b["event_id"] == f"question_answered:kiwi:{q['id']}" and "first" not in b


def test_questions_page_kiwi_tab(client, KIWI):
    q = lucy_asks_kiwi(client, "키위 탭 질문")
    page = client.get("/questions?to=kiwi").text
    assert "키위 탭 질문" in page and "키위가 답할 질문 (1)" in page
    mcp(client, KIWI, "answer_question", id=q["id"], action="close", answer="끝")
    assert "키위 탭 질문" not in client.get("/questions?to=kiwi").text
    arch = client.get("/questions?to=kiwi&view=archive").text
    assert "키위 탭 질문" in arch and "끝" in arch and "키위가 답할 질문 (1)" in arch
