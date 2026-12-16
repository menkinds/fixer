import re

from app import db, scheduler, tachikoma
from tests.test_flow import WH_SECRET, webhook_on, wh  # noqa: F401
from tests.test_mcp_dispatch import LARA, LUCY, MOTOKO, client, env, hook, make, mcp  # noqa: F401


def ask(client, token, **kw):
    kw.setdefault("title", "어느 DB를 쓸까요?")
    return mcp(client, token, "ask_lucy", **kw)


def test_lane_follows_token_and_agent_is_shown(client):
    code, q = ask(client, LARA, body="자세히", agent="Lara")
    assert code == 200 and q["lane"] == "personal" and q["agent"] == "Lara" and q["status"] == "open"
    code, c = ask(client, MOTOKO, title="회사 질문")
    assert c["lane"] == "company" and c["agent"] == "motoko"
    page = client.get("/questions?to=lucy").text
    assert "어느 DB를 쓸까요?" in page and "Lara" in page and "회사 질문" in page


def test_company_token_cannot_see_or_create_personal(client):
    _, p = ask(client, LARA, title="개인 비밀")
    _, c = ask(client, MOTOKO, title="회사 것")
    code, rows = mcp(client, MOTOKO, "list_questions")
    assert code == 200 and [r["id"] for r in rows] == [c["id"]]
    assert {r["id"] for r in mcp(client, LUCY, "list_questions")[1]} == {p["id"], c["id"]}
    assert mcp(client, MOTOKO, "answer_question", id=p["id"], action="close", answer="x")[0] == 403
    # a company token cannot attach a personal task
    tid = make(client)
    assert ask(client, MOTOKO, task_id=tid)[0] == 403
    # no way to choose the lane
    assert ask(client, MOTOKO, lane="personal")[0] in (200, 400)  # schema has no lane; stored lane stays company
    assert all(r["lane"] == "company" for r in mcp(client, MOTOKO, "list_questions")[1])


def test_lucy_token_uses_task_lane(client):
    tid = make(client)
    code, q = ask(client, LUCY, task_id=tid)
    assert code == 200 and q["lane"] == "personal" and q["task_id"] == tid


def test_validation(client):
    assert ask(client, LARA, title="")[0] == 400
    assert ask(client, LARA, title=3)[0] == 400
    assert ask(client, LARA, task_id="nope")[0] == 404


def test_http_api(client):
    r = client.post("/api/questions", json={"title": "API 질문", "agent": "Codex"}, headers={"Authorization": f"Bearer {MOTOKO}"})
    assert r.status_code == 201 and r.json()["lane"] == "company" and r.json()["agent"] == "Codex"
    assert client.post("/api/questions", json={"title": "x"}).status_code == 401
    assert client.post("/api/questions", json={"title": "x", "lane": "personal"},
                       headers={"Authorization": f"Bearer {MOTOKO}"}).status_code == 400


def test_question_asked_webhook(client, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    code, q = ask(client, LARA)
    assert len(wh.calls) == 1
    c = wh.calls[0]
    assert c["auth"] == f"Bearer {WH_SECRET}"
    assert c["body"] == {"event": "question_asked", "question_id": q["id"], "agent": "lara", "lane": "personal",
                         "task_id": None, "event_id": f"question_asked:{q['id']}"}
    client.post("/api/questions", json={"title": "b"}, headers={"Authorization": f"Bearer {MOTOKO}"})
    assert len(wh.calls) == 2 and wh.calls[1]["body"]["lane"] == "company"


def test_question_asked_webhook_for_lara_job(client, env, hook, wh, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    webhook_on(monkeypatch, wh)
    make(client)
    tachikoma.run_pass()
    hook.jobs["job-1"] = (200, {"status": "done", "summary": "x\n## 질문\n1. A?\n2. B?"})
    scheduler.poll_once()
    events = [c["body"]["event"] for c in wh.calls]
    assert events.count("job_ended") == 1 and events.count("question_asked") == 2
    qa = [c["body"] for c in wh.calls if c["body"]["event"] == "question_asked"][0]
    assert qa["agent"] == "lara" and qa["lane"] == "personal" and qa["task_id"]


def test_close_and_escalate_without_hook_job(client):
    _, q1 = ask(client, LARA, title="닫을 질문")
    code, out = mcp(client, LUCY, "answer_question", id=q1["id"], action="close", answer="이렇게 하세요")
    assert code == 200 and out["question"]["status"] == "answered" and out["question"]["answer"] == "이렇게 하세요"
    assert out["task"] is None
    _, q2 = ask(client, LARA, title="올릴 질문", body="배경")
    code, out = mcp(client, LUCY, "answer_question", id=q2["id"], action="escalate", answer="용진 확인")
    assert code == 200 and out["question"]["status"] == "escalated"
    oq = mcp(client, LUCY, "list_questions", to="owner")[1]
    assert [o["title"] for o in oq] == ["올릴 질문"] and "용진 확인" in oq[0]["body"] and "배경" in oq[0]["body"]
    assert "올릴 질문" in client.get("/questions?to=owner").text
    # answered twice is refused
    assert mcp(client, LUCY, "answer_question", id=q1["id"], action="close")[0] == 409


def test_follow_up_needs_hook_job(client):
    _, q = ask(client, LARA)
    code, out = mcp(client, LUCY, "answer_question", id=q["id"], action="follow_up", answer="go")
    assert code == 400 and "hook job" in out["error"]
    assert db.get_question(q["id"])["status"] == "open"


def test_withdraw_only_lucy_and_archive(client):
    _, oq = mcp(client, LUCY, "ask_owner", title="이제 필요 없음")
    assert mcp(client, LARA, "withdraw_owner_question", id=oq["id"])[0] == 403
    assert mcp(client, MOTOKO, "withdraw_owner_question", id=oq["id"])[0] == 403
    assert db.get_owner_question(oq["id"])["status"] == "open"
    code, out = mcp(client, LUCY, "withdraw_owner_question", id=oq["id"], note="PR이 이미 머지됨")
    assert code == 200 and out["status"] == "withdrawn" and out["withdrawn_note"] == "PR이 이미 머지됨"
    assert mcp(client, LUCY, "list_questions", to="owner")[1] == []
    assert mcp(client, LUCY, "list_questions", to="owner", status="withdrawn")[1][0]["id"] == oq["id"]
    assert mcp(client, LUCY, "withdraw_owner_question", id=oq["id"])[0] == 409
    assert mcp(client, LUCY, "withdraw_owner_question", id="nope")[0] == 404
    # the owner can not answer it any more
    assert client.post(f"/questions/owner/{oq['id']}/answer", data={"answer": "x"}).status_code == 409
    open_page = client.get("/questions?to=owner").text
    assert "이제 필요 없음" not in open_page and "view=archive" in open_page and "보관함 보기 (1)" in open_page
    arch = client.get("/questions?to=owner&view=archive").text
    assert "이제 필요 없음" in arch and "루시가 거둠" in arch and "PR이 이미 머지됨" in arch
    assert "열린 질문 보기" in arch


def test_lucy_archive_link_and_list(client):
    _, q = ask(client, LARA, title="보관될 질문")
    mcp(client, LUCY, "answer_question", id=q["id"], action="close", answer="답")
    assert "보관될 질문" not in client.get("/questions?to=lucy").text
    page = client.get("/questions?to=lucy&view=archive").text
    assert "보관될 질문" in page and "답변 완료" in page and 'href="/questions?to=lucy&view=archive"' in client.get("/questions?to=lucy").text


def test_archive_pagination(client):
    for i in range(101):
        _, q = ask(client, LARA, title=f"AQ{i:03d}")
        db.close_question(q["id"], "ok")
    p1 = client.get("/questions?to=lucy&view=archive").text
    assert len(set(re.findall(r"AQ\d{3}", p1))) == 100 and 'data-lucide="chevron-right"' in p1
    p2 = client.get("/questions?to=lucy&view=archive&page=2").text
    assert len(set(re.findall(r"AQ\d{3}", p2))) == 1 and 'data-lucide="chevron-left"' in p2 and "view=archive" in p2


def test_old_database_is_migrated(tmp_path, monkeypatch):
    import sqlite3

    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path))
    db._ready.clear()
    db.init_db()
    c = sqlite3.connect(tmp_path / "fixer.db")
    c.executescript("""
        DROP TABLE questions; DROP TABLE owner_questions;
        CREATE TABLE questions (id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks (id), job_id TEXT, pr_url TEXT,
          text TEXT NOT NULL, created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open'
          CHECK (status IN ('open','answered','escalated')), answer TEXT, answered_at TEXT, follow_up_job_id TEXT);
        CREATE TABLE owner_questions (id TEXT PRIMARY KEY, task_id TEXT REFERENCES tasks (id), repo TEXT, pr TEXT,
          title TEXT NOT NULL, body TEXT, created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open'
          CHECK (status IN ('open','answered')), answer TEXT, answered_at TEXT, source_task_id TEXT);
        INSERT INTO owner_questions (id, title, created_at) VALUES ('o1', 'old owner', '2026-01-01');
    """)
    t = db.create_task("personal", "T", None, None, "a/b", None, None, None)
    c.execute("INSERT INTO questions (id, task_id, text, created_at) VALUES ('q1', ?, 'old q', '2026-01-01')", (t["id"],))
    c.commit(); c.close()
    db._ready.clear()
    db.init_db()
    q = db.get_question("q1")
    assert q["lane"] == "personal" and q["agent"] == "lara" and q["repo"] == "a/b"
    assert db.withdraw_owner_question("o1", "n")["status"] == "withdrawn"


def test_hermes_answered_tab(client):
    """Tab order is Hermes, Lucy, owner. Hermes archive lists only questions Hermes closed; Lucy archive leaves them out."""
    _, h = ask(client, LARA, title="헤르메스가 푼 질문")
    _, l = ask(client, LARA, title="루시가 푼 질문")
    _, o = ask(client, LARA, title="아직 열린 질문")
    assert db.mark_sent_to_hermes(h["id"])
    assert db.answer_from_first_responder(h["id"], "에르메스 답입니다")
    db.close_question(l["id"], "루시 답입니다")
    page = client.get("/questions?to=hermes&view=archive").text
    assert "헤르메스가 푼 질문" in page and "에르메스 답입니다" in page
    assert "루시가 푼 질문" not in page and "아직 열린 질문" not in page
    assert page.index("to=hermes") < page.index("to=lucy") < page.index("to=owner")
    arch = client.get("/questions?to=lucy&view=archive").text
    assert "루시가 푼 질문" in arch and "헤르메스가 푼 질문" not in arch
    assert "에르메스가 답할 질문 (1)" in page and "</svg> 에르메스가 답할" not in page
