"""작업 화면의 '관련 기록': 그 작업을 가리키는 질문·답변·작업 기록을 누가 답했는지로 나눠 보여 준다."""

from app import db, events
from tests.test_mcp_dispatch import client, env, hook, make  # noqa: F401


def _q(tid, text, route_to=None):
    q = db.create_lucy_question("personal", "lara", text, "", tid, "menkinds/fixer", None)
    if route_to:
        conn = db.connect()
        conn.execute("UPDATE questions SET route_to = ? WHERE id = ?", (route_to, q["id"]))
        conn.commit()
        conn.close()
    return q["id"]


def test_links_split_by_who_answered(client):  # noqa: F811
    tid = make(client, title="저장소 선택")
    db.close_question(_q(tid, "에르메스가 푼 질문", "hermes"), "(무료 LLM) fixer 같아요")
    db.close_question(_q(tid, "루시가 푼 질문", "lucy"), "그렇게 하세요")
    db.close_question(_q(tid, "용용이 푼 질문", "lucy"), "(용용 답변) 저장소는 studios")
    _q(tid, "아직 열린 질문", "hermes")
    oq = db.create_owner_question("주인 확인", "", tid, "menkinds/fixer", None)
    db.answer_owner_question(oq["id"], "좋아요")
    events.record("job_ended", "ok", actor="lara", task_id=tid, note="PR 열었음", notify=False)
    other = make(client, title="다른 작업")
    _q(other, "다른 작업 질문")

    links = db.task_links(tid)
    assert [q["title"] for q in links["hermes"]] == ["에르메스가 푼 질문"]
    assert [q["title"] for q in links["lucy"]] == ["루시가 푼 질문"]
    assert {q["title"] for q in links["owner"]} == {"용용이 푼 질문", "주인 확인"}
    assert [(q["text"], q["holder"]) for q in links["open"]] == [("아직 열린 질문", "hermes")]
    assert [e["note"] for e in links["events"] if e["kind"] == "job_ended"] == ["PR 열었음"]

    html = client.get(f"/personal/tasks/{tid}").text
    sec = html.split('id="links"')[1].split("</details>")[0]
    for text in ("에르메스 답변", "루시 답변", "용용 답변", "답을 기다리는 질문", "fixer 같아요", "좋아요", "PR 열었음",
                 f"/events?task={tid}"):
        assert text in sec
    assert "다른 작업 질문" not in sec


def test_empty_links(client):  # noqa: F811
    tid = make(client)
    sec = client.get(f"/personal/tasks/{tid}").text.split('id="links"')[1].split("</details>")[0]
    assert "아직 없습니다" in sec or "작업 기록" in sec  # creating a task may already record an event


def test_send_records_dispatch_event_with_job_id(client, hook, monkeypatch):  # noqa: F811
    from app import tachikoma
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    tid = make(client, title="헤더")
    tachikoma.run_pass()
    evs = [e for e in db.task_links(tid)["events"] if e["kind"] == "dispatched"]
    assert len(evs) == 1 and "job-1" in evs[0]["note"]
    assert "job:job-1" in (events.list_events(tid)[0]["tags"] or "") or any(
        "job:job-1" in (e["tags"] or "") for e in events.list_events(tid))
    html = client.get(f"/personal/tasks/{tid}").text
    assert "러너 작업 job-1" in html and "라라에게 보냄" in html


def test_failed_send_records_dispatch_failed(client, hook, monkeypatch):  # noqa: F811
    from app import tachikoma
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    hook.status = 500
    tid = make(client, title="헤더")
    tachikoma.run_pass()
    evs = [e for e in db.task_links(tid)["events"] if e["kind"] == "dispatch_failed"]
    assert len(evs) == 1 and evs[0]["result"] == "fail" and "보내지 못함" in evs[0]["note"]
