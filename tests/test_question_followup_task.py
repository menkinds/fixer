from tests.test_ask_lucy import ask
from tests.test_mcp_dispatch import LARA, LUCY, client, env, hook, make, mcp  # noqa: F401


def answer(client, q, **kw):
    return mcp(client, LUCY, "answer_question", id=q["id"], **kw)


def is_open(client, q):
    return any(x["id"] == q["id"] for x in mcp(client, LUCY, "list_questions", status="open")[1])


def test_valid_followup_id_full_and_prefix(client):
    tid = make(client, title="후속 고치기")
    _, q1 = ask(client, LARA, title="첫 질문")
    code, out = answer(client, q1, action="close", answer="따로 고칩니다", followup_task_id=tid)
    assert code == 200 and out["question"]["followup_task_id"] == tid
    _, q2 = ask(client, LARA, title="둘째 질문")
    code, out = answer(client, q2, action="escalate", answer="용진 확인", followup_task_id=tid[:8].upper())
    assert code == 200 and out["question"]["followup_task_id"] == tid
    html = client.get("/questions?to=lucy&view=archive").text
    assert f'/personal/tasks/{tid}"' in html and "후속 작업 " + tid[:8] in html


def test_unknown_followup_id_rejected(client):
    _, q = ask(client, LARA, title="질문")
    for bad in ("0" * 32, "deadbeef", "xyz", "abc"):
        code, out = answer(client, q, action="close", answer="끝", followup_task_id=bad)
        assert code == 400, bad
    assert is_open(client, q)


def test_promise_without_task_id_rejected(client):
    _, q = ask(client, LARA, title="질문")
    for text in ("따로 고칩니다", "추후 후속 작업으로 처리합니다", "Will do in a Follow-Up Task"):
        code, out = answer(client, q, action="close", answer=text)
        assert code == 400 and "create_task" in out["error"], text
        assert is_open(client, q)
    assert answer(client, q, action="escalate", answer="추후 처리")[0] == 400
    assert is_open(client, q)


def test_promise_with_task_id_ok(client):
    tid = make(client)
    _, q1 = ask(client, LARA, title="a")
    assert answer(client, q1, action="close", answer="따로 고칩니다", followup_task_id=tid)[0] == 200
    _, q2 = ask(client, LARA, title="b")
    code, out = answer(client, q2, action="close", answer=f"후속 작업 {tid[:10]} 에서 처리")
    assert code == 200 and out["question"]["status"] == "answered"
    _, q3 = ask(client, LARA, title="c")
    assert answer(client, q3, action="close", answer="추후 처리 deadbeef")[0] == 400


def test_plain_answer_unchanged(client):
    _, q = ask(client, LARA, title="질문")
    code, out = answer(client, q, action="close", answer="  그대로 두세요  ")
    assert code == 200 and out["question"]["answer"] == "그대로 두세요" and out["question"]["followup_task_id"] is None
