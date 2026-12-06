import re
import sqlite3

import pytest

from app import db, mcp as mcp_mod, scheduler, spec_prompt, tachikoma
from app.config import load_settings
from app.questions import parse_questions
from tests.test_mcp_dispatch import (HOOK_SECRET, LARA, LUCY, client, env, hook, make, mcp, past, row)  # noqa: F401

PR = "https://github.com/menkinds/fixer/pull/30"
SAVE, Q = spec_prompt.SAVE_HEADING, "## 질문"


def heads(text):
    return len(re.findall(r"^## 질문$", text, re.M))


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")


def finish(client, env, hook, summary, **extra):
    """Send one task, end its job with `summary`, poll once. Return the task id."""
    tid = make(client)
    tachikoma.run_pass()
    hook.jobs["job-1"] = (200, {"status": "done", "pr_url": PR, "summary": summary, **extra})
    scheduler.poll_once()
    return tid


def qrows(env, tid):
    c = sqlite3.connect(env / "fixer.db")
    c.row_factory = sqlite3.Row
    return [dict(r) for r in c.execute("SELECT * FROM questions WHERE task_id=?", (tid,))]


# ---- parser ----------------------------------------------------------------

def test_parse_items():
    text = "Done.\n\n## 질문\n1. Use A or B?\n2) Which port?\n   Say why.\n- Third one\n\n## Next\nx"
    assert parse_questions(text) == ["Use A or B?", "Which port? Say why.", "Third one"]


def test_parse_paragraphs_and_none():
    assert parse_questions("## 질문\nFirst one?\n\nSecond one?") == ["First one?", "Second one?"]
    for body in ("none", "None", "  없음  ", "N/A", "No questions", "`none`", "- none"):
        assert parse_questions(f"x\n## 질문\n{body}\n") == [], body
    assert parse_questions("") == [] and parse_questions(None) == []
    assert parse_questions("No section here. 질문 maybe?") == []
    assert parse_questions("## 질문\n\n") == []


# ---- spec ------------------------------------------------------------------

def test_every_prompt_has_questions_section(client, env, hook, on):
    own = "Do it.\n\nRun /save and update README_CLAUDE.md."
    for kw in ({"prompt": own}, {}, {"prompt": own + "\n\n## 질문\nnone"}):
        spec = spec_prompt.build_spec({"title": "t", "body": None, "repo": "a/b", "prompt": kw.get("prompt")})
        assert heads(spec) == 1
    tid = make(client, prompt=own)
    tachikoma.run_pass()
    sent = hook.calls[0]["body"]["prompt"]
    assert heads(sent) == 1 and "/save" in sent
    assert row(env, tid)["prompt"] == own  # the owner field stays unchanged
    assert "Do not guess a blocking decision" in spec_prompt.standard_rules()


# ---- eligibility -----------------------------------------------------------

@pytest.mark.parametrize("triage", [None, "", "later"])
def test_no_post_without_triage_now(client, env, hook, on, triage):
    make(client, triage=triage)
    tachikoma.run_pass()
    assert hook.calls == []


def test_prep_not_posted_until_approve_then_posted(client, env, hook, on):
    tid = make(client, triage="prep")
    tachikoma.run_pass()
    assert hook.calls == [] and row(env, tid)["status"] == "prep"
    r = client.post(f"/api/tasks/{tid}/approve", headers={"Authorization": f"Bearer {LUCY}"})
    assert r.status_code == 200
    tachikoma.run_pass()
    assert len(hook.calls) == 1 and row(env, tid)["triage"] == "prep"  # approved, triage prep, still sent


def test_new_now_posted_and_needs_answer_not_posted(client, env, hook, on):
    tid = make(client)
    tachikoma.run_pass()
    assert len(hook.calls) == 1
    t = dict(row(env, tid), status="needs_answer", job_id=None, dispatch_status=None)
    assert not db.is_eligible(t)
    for status in ("held", "prep", "new"):
        assert not db.is_eligible(dict(t, status=status, triage=None))
        assert not db.is_eligible(dict(t, status=status, triage="later"))


def test_restore_status_never_makes_ineligible_eligible():
    base = {"resume_status": None, "triage": None}
    assert db._restore_status(base) == "held"
    assert db._restore_status({**base, "triage": "later"}) == "held"
    assert db._restore_status({"resume_status": "new", "triage": None}) == "held"
    assert db._restore_status({"resume_status": "approved", "triage": "later"}) == "approved"
    assert db._restore_status({"resume_status": None, "triage": "now"}) == "new"
    assert db._restore_status({"resume_status": "new", "triage": "now"}) == "new"


def test_failed_send_old_row_empty_triage_not_resent(client, env, hook, on):
    tid = make(client)
    db.claim_task(tid, "lara", sending=True)  # the task is sent, then the owner clears triage
    c = sqlite3.connect(env / "fixer.db")
    c.execute("UPDATE tasks SET triage = NULL, resume_status = NULL WHERE id = ?", (tid,))  # old row: no resume_status
    c.commit()
    db.apply_poll(tid, None, "stale_send", note="x", stale_before="9999-01-01T00:00:00+00:00")
    c.execute("UPDATE tasks SET next_attempt_at = NULL WHERE id = ?", (tid,))
    c.commit()
    c.close()
    assert row(env, tid)["status"] == "held" and not db.is_eligible(db.get_task(tid))
    tachikoma.run_pass()
    assert hook.calls == []


# ---- job end ---------------------------------------------------------------

def test_done_with_questions_needs_answer(client, env, hook, on):
    tid = finish(client, env, hook, "Partial.\n\n## 질문\n1. Which DB?\n2. Keep old API?\n")
    r = row(env, tid)
    assert r["status"] == "needs_answer" and r["pr_url"] == PR and "Partial" in r["result_note"]
    assert sorted(q["text"] for q in qrows(env, tid)) == ["Keep old API?", "Which DB?"]
    assert {q["status"] for q in qrows(env, tid)} == {"open"}
    scheduler.poll_once()
    assert len(qrows(env, tid)) == 2  # the same job is not applied twice
    assert len(hook.calls) == 1


def test_done_with_none_is_done(client, env, hook, on):
    tid = finish(client, env, hook, "All good.\n\n## 질문\nnone")
    assert row(env, tid)["status"] == "done" and qrows(env, tid) == []


def test_branch_and_questions_in_error_field(client, env, hook, on):
    tid = make(client)
    tachikoma.run_pass()
    hook.jobs["job-1"] = (200, {"status": "timeout", "error": "stopped\n## 질문\nWhich?", "branch": "claude/x-1"})
    scheduler.poll_once()
    r = row(env, tid)
    assert r["status"] == "needs_answer" and r["job_branch"] == "claude/x-1" and r["job_result"] == "failed"


def test_usage_limit_not_parsed(client, env, hook, on):
    tid = make(client)
    tachikoma.run_pass()
    hook.jobs["job-1"] = (200, {"status": "failed", "error": "You've hit your 5-hour limit\n## 질문\nQ?",
                                "quota": {"status": "rejected"}})
    scheduler.poll_once()
    assert qrows(env, tid) == [] and row(env, tid)["status"] != "needs_answer"


# ---- migration -------------------------------------------------------------

def test_old_db_accepts_needs_answer(tmp_path, monkeypatch):
    d = tmp_path / "old"
    d.mkdir()
    c = sqlite3.connect(d / "fixer.db")
    c.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, lane TEXT NOT NULL, title TEXT NOT NULL, body TEXT,"
              " status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','held','prep','approved','queued',"
              "'running','done','failed','escalated','closed','archived')), triage TEXT, source_key TEXT,"
              " created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
    c.execute("INSERT INTO tasks (id, lane, title, created_at, updated_at) VALUES ('a','personal','keep','t','t')")
    c.commit()
    c.close()
    monkeypatch.setenv("FIXER_DATA_DIR", str(d))
    old = sqlite3.connect(d / "fixer.db")
    with pytest.raises(sqlite3.IntegrityError):
        old.execute("UPDATE tasks SET status = 'needs_answer'")
    old.close()
    db.init_db()
    db.init_db()
    c = sqlite3.connect(d / "fixer.db")
    c.execute("UPDATE tasks SET status = 'needs_answer' WHERE id = 'a'")
    c.commit()
    assert c.execute("SELECT title, status FROM tasks").fetchall() == [("keep", "needs_answer")]
    assert c.execute("SELECT COUNT(*) FROM questions").fetchone() == (0,)
    assert db.get_task("a")["status"] == "needs_answer"


# ---- web -------------------------------------------------------------------

def test_questions_page_and_header(client, env, hook, on):
    tid = finish(client, env, hook, "x\n## 질문\n1. Which DB?")
    html = client.get("/questions").text
    assert "Which DB?" in html and f"/personal/tasks/{tid}" in html and PR in html
    assert "질문함" in client.get("/personal").text and 'href="/questions"' in client.get("/").text
    assert "답변 대기" in client.get("/personal").text


def test_questions_page_empty(client):
    assert "열린 질문이 없습니다" in client.get("/questions").text


# ---- MCP -------------------------------------------------------------------

def test_list_questions_read_scope(client, env, hook, on):
    tid = finish(client, env, hook, "x\n## 질문\n1. Which DB?")
    code, qs = mcp(client, LUCY, "list_questions")
    assert code == 200 and [q["text"] for q in qs] == ["Which DB?"] and qs[0]["task_id"] == tid
    assert qs[0]["pr_url"] == PR and qs[0]["task_title"] == "Fix it" and qs[0]["job_id"] == "job-1"
    assert mcp(client, LUCY, "list_questions", status="answered")[1] == []
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_questions", "arguments": {}}}
    assert mcp_mod.handle(msg, ("personal", "company"), "read")["result"]["isError"] is False
    msg["params"] = {"name": "answer_question", "arguments": {"id": qs[0]["id"], "action": "close"}}
    assert mcp_mod.handle(msg, ("personal", "company"), "read")["result"]["isError"] is True
    assert mcp(client, LARA, "list_questions")[0] == 200


def test_follow_up_posts_same_branch(client, env, hook, on):
    tid = finish(client, env, hook, "x\n## 질문\n1. Which DB?", branch="claude/feat-9")
    qid = mcp(client, LUCY, "list_questions")[1][0]["id"]
    code, out = mcp(client, LUCY, "answer_question", id=qid, answer="Use SQLite.", action="follow_up")
    assert code == 200 and out["question"]["status"] == "answered"
    assert len(hook.calls) == 2
    body = hook.calls[1]["body"]
    assert body["base"] == "claude/feat-9" and body["thread"] == tid and body["create_pr"] is True
    assert "Use SQLite." in body["prompt"] and "Which DB?" in body["prompt"] and PR in body["prompt"]
    assert SAVE in body["prompt"] and heads(body["prompt"]) == 1
    r = row(env, tid)
    assert r["status"] == "running" and r["job_id"] == "job-2" and r["sent_prompt"] == body["prompt"]
    assert qrows(env, tid)[0]["follow_up_job_id"] == "job-2"
    assert len(db.list_tasks("personal")) == 1
    assert mcp(client, LUCY, "answer_question", id=qid, answer="again", action="follow_up")[0] == 409
    assert len(hook.calls) == 2
    # the follow-up job ends clean: the task is done
    hook.jobs["job-2"] = (200, {"status": "done", "pr_url": PR, "summary": "ok\n## 질문\nnone"})
    scheduler.poll_once()
    assert row(env, tid)["status"] == "done"


def test_follow_up_unknown_branch_keeps_base(client, env, hook, on):
    tid = finish(client, env, hook, "x\n## 질문\nWhich?")
    qid = mcp(client, LUCY, "list_questions")[1][0]["id"]
    assert mcp(client, LUCY, "answer_question", id=qid, answer="A", action="follow_up")[0] == 200
    body = hook.calls[1]["body"]
    assert body["base"] == "main" and "branch name is unknown" in body["prompt"]


def test_follow_up_failed_post_keeps_question_open(client, env, hook, on):
    tid = finish(client, env, hook, "x\n## 질문\nWhich?")
    qid = mcp(client, LUCY, "list_questions")[1][0]["id"]
    hook.status = 500
    assert mcp(client, LUCY, "answer_question", id=qid, answer="A", action="follow_up")[0] == 502
    assert row(env, tid)["status"] == "needs_answer" and qrows(env, tid)[0]["status"] == "open"


def test_escalate_makes_non_eligible_check_task(client, env, hook, on):
    tid = finish(client, env, hook, "x\n## 질문\nWhich DB?")
    qid = mcp(client, LUCY, "list_questions")[1][0]["id"]
    code, out = mcp(client, LUCY, "answer_question", id=qid, answer="Ask owner", action="escalate")
    assert code == 200 and out["question"]["status"] == "escalated"
    new = db.get_task(out["escalation_task"]["id"])
    assert new["lane"] == "personal" and new["title"].startswith("[확인] ") and new["triage"] == "later"
    assert new["status"] == "held" and not db.is_eligible(new)
    assert "Which DB?" in new["body"] and tid in new["body"] and PR in new["body"] and "Ask owner" in new["body"]
    tachikoma.run_pass()
    assert len(hook.calls) == 1
    assert row(env, tid)["status"] == "done"  # last question handled, hook job had succeeded


def test_close_keeps_task_waiting_while_others_open(client, env, hook, on):
    tid = finish(client, env, hook, "x\n## 질문\n1. A?\n2. B?")
    q1, q2 = [q["id"] for q in mcp(client, LUCY, "list_questions")[1]]
    assert mcp(client, LUCY, "answer_question", id=q1, answer="n", action="close")[0] == 200
    assert row(env, tid)["status"] == "needs_answer" and len(hook.calls) == 1
    assert mcp(client, LUCY, "answer_question", id=q2, action="close")[0] == 200
    assert row(env, tid)["status"] == "done" and len(hook.calls) == 1


def test_close_after_failed_job_stays_failed(client, env, hook, on):
    tid = make(client)
    tachikoma.run_pass()
    hook.jobs["job-1"] = (200, {"status": "timeout", "error": "late\n## 질문\nQ?"})
    scheduler.poll_once()
    qid = mcp(client, LUCY, "list_questions")[1][0]["id"]
    mcp(client, LUCY, "answer_question", id=qid, action="close")
    assert row(env, tid)["status"] == "failed"


def test_answer_lane_denied_and_bad_args(client, env, hook, on):
    finish(client, env, hook, "x\n## 질문\nQ?")
    qid = mcp(client, LUCY, "list_questions")[1][0]["id"]
    assert mcp(client, LUCY, "answer_question", id=qid, action="nope")[0] == 400
    assert mcp(client, LUCY, "answer_question", id=qid, action="follow_up")[0] == 400
    assert mcp(client, LUCY, "answer_question", id="zzz", action="close")[0] == 404
    with pytest.raises(mcp_mod.ToolFail) as e:
        mcp_mod.call_tool("answer_question", {"id": qid, "action": "close"}, ("company",))
    assert e.value.code == 403


def test_answered_question_moves_to_archive_with_answer(client, env, hook, on):
    tid = finish(client, env, hook, "x\n## 질문\n1. Which DB?")
    assert "보관된 질문이 없습니다" in client.get("/questions").text
    qid = mcp(client, LUCY, "list_questions")[1][0]["id"]
    mcp(client, LUCY, "answer_question", id=qid, answer="Use SQLite.", action="close")
    html = client.get("/questions").text
    assert "열린 질문이 없습니다" in html
    arch = html.split('id="sec-archive"')[1]
    assert "Which DB?" in arch and "Use SQLite." in arch and "답변 완료" in arch and "KST" in arch
    assert f"/personal/tasks/{tid}" in arch


def test_dates_on_lane_card_task_page_and_question(client, env, hook, on):
    tid = finish(client, env, hook, "x\n## 질문\n1. Which DB?")
    assert f"/personal/tasks/{tid}" in client.get("/personal").text and "KST" in client.get("/personal").text
    assert "작성" in client.get(f"/personal/tasks/{tid}").text
    assert "KST" in client.get("/questions").text


def test_user_can_mark_archived_question_done_and_undo(client, env, hook, on):
    finish(client, env, hook, "x\n## 질문\n1. Which DB?")
    qid = mcp(client, LUCY, "list_questions")[1][0]["id"]
    assert client.post(f"/questions/{qid}/done", follow_redirects=False).status_code == 409  # still open
    mcp(client, LUCY, "answer_question", id=qid, answer="Use SQLite.", action="close")
    arch = client.get("/questions").text.split('id="sec-archive"')[1]
    assert "완료 표시" in arch and "완료 취소" not in arch
    r = client.post(f"/questions/{qid}/done", data={"done": "1"}, follow_redirects=False)
    assert r.status_code == 303
    arch = client.get("/questions").text.split('id="sec-archive"')[1]
    assert "완료 취소" in arch and "card done" in arch
    client.post(f"/questions/{qid}/done", data={"done": "0"}, follow_redirects=False)
    arch = client.get("/questions").text.split('id="sec-archive"')[1]
    assert "완료 표시" in arch and "card done" not in arch
    assert client.post("/questions/nope/done", follow_redirects=False).status_code == 404
