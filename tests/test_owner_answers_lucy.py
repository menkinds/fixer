from app import db
from tests.test_mcp_dispatch import LARA, LUCY, client, env, hook, mcp  # noqa: F401


def ask(client, **kw):
    kw.setdefault("title", "로그 파일 위치는?")
    code, q = mcp(client, LARA, "ask_lucy", **kw)
    assert code == 200, q
    return q


def test_lucy_tab_shows_owner_answer_form(client):
    q = ask(client)
    page = client.get("/questions?to=lucy").text
    assert f"/questions/lucy/{q['id']}/answer" in page and "내가 대신 답하기" in page
    assert "follow_up" not in page  # not a hook job question


def test_owner_closes_lucy_question_with_answer(client):
    q = ask(client)
    r = client.post(f"/questions/lucy/{q['id']}/answer", data={"answer": "data/logs 에 있음"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/questions?to=lucy"
    got = db.get_question(q["id"])
    assert got["status"] == "answered" and got["answer"] == "(용용 답변) data/logs 에 있음"
    assert client.post(f"/questions/lucy/{q['id']}/answer", data={"answer": "again"}).status_code == 409
    assert "data/logs" in client.get("/questions?to=lucy&view=archive").text


def test_owner_closes_without_answer(client):
    q = ask(client)
    client.post(f"/questions/lucy/{q['id']}/answer", data={"answer": " "})
    got = db.get_question(q["id"])
    assert got["status"] == "answered" and got["answer"] == "(용용이 닫음)"


def test_unknown_question_and_bad_action(client):
    assert client.post("/questions/lucy/nope/answer", data={"answer": "x"}).status_code == 404
    q = ask(client)
    assert client.post(f"/questions/lucy/{q['id']}/answer", data={"answer": "x", "action": "bogus"}).status_code == 400
    r = client.post(f"/questions/lucy/{q['id']}/answer", data={"answer": "", "action": "follow_up"})
    assert r.status_code == 400 and db.get_question(q["id"])["status"] == "open"
