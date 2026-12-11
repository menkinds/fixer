"""Lucy wakes once per real event: one signal per PR, no wake for retries, event_id, claim, resend."""

from datetime import datetime, timedelta, timezone

from app import automerge, db, lucy_webhook, scheduler
from tests.test_flow import PR, WH_SECRET, end_job, on, webhook_on, wh  # noqa: F401
from tests.test_mcp_dispatch import LARA, LUCY, client, env, hook, make, mcp  # noqa: F401


def tachikoma_questions():
    return [q for q in db.list_questions(None) if q["agent"] == automerge.REVIEW_AGENT]


def test_job_end_with_pr_one_webhook_no_tachikoma_question(client, env, hook, wh, on, monkeypatch):
    webhook_on(monkeypatch, wh)
    tid = end_job(client, hook, on)
    assert [c["body"]["event"] for c in wh.calls] == ["job_ended"]
    assert wh.calls[0]["body"]["event_id"] == f"job_ended:{tid}:job-1:needs_review"
    assert tachikoma_questions() == []
    automerge.wake(tid, "needs_review", ["merge_failed"], "again")  # same job: still one webhook
    assert len(wh.calls) == 1 and tachikoma_questions() == []


def test_failed_with_scheduled_retry_sends_no_webhook(client, env, hook, wh, on, monkeypatch):
    webhook_on(monkeypatch, wh)
    tid = make(client)
    from app import tachikoma
    tachikoma.run_pass()
    hook.jobs["job-1"] = (200, {"status": "failed", "error": "boom"})
    scheduler.poll_once()
    assert db.get_task(tid)["status"] != "escalated"
    assert wh.calls == []  # a retry is scheduled: nothing for Lucy
    from app import events
    assert any("루시는 깨우지 않음" in (e["note"] or "") for e in events.list_events(tid))  # 문서함 entry


def test_job_retry_sends_no_webhook(client, env, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    task = db.get_task(make(client))
    automerge.on_job_end({**task, "job_id": "jr", "status": "approved"}, "retry", "again", "again")
    assert wh.calls == []


def test_failed_without_retry_wakes(client, env, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    task = db.get_task(make(client))
    automerge.on_job_end({**task, "job_id": "je", "status": "escalated"}, "retry", "x", "x")
    automerge.on_job_end({**task, "job_id": "jf", "status": "failed"}, "failed", "x", "x")
    automerge.on_job_end({**task, "job_id": "jd", "status": "done"}, "done", "no pr", "no pr")
    assert [c["body"]["job_id"] for c in wh.calls] == ["je", "jf", "jd"]


def test_wakes_lucy_table():
    w = lucy_webhook.wakes_lucy
    assert w("job_ended", has_pr=True) and w("job_ended") and not w("job_ended", retry_scheduled=True)
    assert w("question_asked") and w("owner_answered")
    assert not w("job_retry") and not w("job_sent") and not w("status_change")


def test_same_event_id_is_never_sent_twice(client, env, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    q = {"id": "q1", "title": "t", "agent": "lara", "lane": "personal", "task_id": None}
    assert lucy_webhook.notify_question_asked(q) is True
    assert lucy_webhook.notify_question_asked(q) is False  # also a later call, e.g. after a restart
    assert [c["body"]["event_id"] for c in wh.calls] == ["question_asked:q1"]
    a = {"id": "q2", "title": "t", "answer": "ok", "answered_at": "x"}
    lucy_webhook.notify_owner_answered(a)
    lucy_webhook.notify_owner_answered(a)
    assert [c["body"]["event_id"] for c in wh.calls] == ["question_asked:q1", "owner_answered:q2"]


def test_second_claim_says_already_claimed(client, env, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    lucy_webhook.notify_question_asked({"id": "q1", "title": "t", "agent": "lara", "lane": "personal", "task_id": None})
    code, out = mcp(client, LUCY, "claim_event", event_id="question_asked:q1")
    assert code == 200 and out["claimed"] and out["claimed_by"] == "lucy"
    code, out = mcp(client, LUCY, "claim_event", event_id="question_asked:q1")
    assert code == 409 and out["error"].startswith("already claimed by lucy at ")
    assert mcp(client, LUCY, "claim_event", event_id="nope")[0] == 404
    assert mcp(client, LARA, "claim_event", event_id="question_asked:q1")[0] == 403
    ok, row = db.claim_lucy_event("question_asked:q1", "lucy")
    assert not ok and row["claimed_by"] == "lucy" and row["claimed_at"]


def later(minutes):
    return datetime.now(timezone.utc) + timedelta(minutes=minutes)


def test_resend_same_event_id_at_most_twice(client, env, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    monkeypatch.setenv("FIXER_LUCY_RESEND_MIN", "30")
    tid = make(client)
    a = {"id": "qa", "title": "t", "answer": "ok", "answered_at": "x", "task_id": tid}
    lucy_webhook.notify_owner_answered(a)
    assert lucy_webhook.resend_pass() == 0  # too soon
    assert lucy_webhook.resend_pass(later(31)) == 1
    assert lucy_webhook.resend_pass(later(31)) == 0  # sent a moment ago
    assert lucy_webhook.resend_pass(later(62)) == 1
    assert lucy_webhook.resend_pass(later(200)) == 0  # 2 resends are the limit
    assert [c["body"]["event_id"] for c in wh.calls] == ["owner_answered:qa"] * 3
    assert [c["body"].get("resend", 0) for c in wh.calls] == [0, 1, 2]
    assert len(db.list_questions(None)) == 0  # no new question


def test_claimed_event_is_not_resent(client, env, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    lucy_webhook.notify_owner_answered({"id": "qb", "title": "t", "answer": "ok", "answered_at": "x"})
    db.claim_lucy_event("owner_answered:qb", "lucy")
    assert lucy_webhook.resend_pass(later(31)) == 0 and len(wh.calls) == 1


def test_resend_off_with_zero(client, env, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    monkeypatch.setenv("FIXER_LUCY_RESEND_MIN", "0")
    lucy_webhook.notify_owner_answered({"id": "qc", "title": "t", "answer": "ok", "answered_at": "x"})
    assert lucy_webhook.resend_pass(later(500)) == 0


def test_pr_question_closes_when_pr_is_merged(client, env, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    tid = make(client)
    q = db.create_lucy_question("personal", "lara", "PR 확인?", None, tid, "menkinds/fixer", PR)
    n = len(wh.calls)
    monkeypatch.setenv("FIXER_GITHUB_TOKEN", "fake-gh")
    from app import github
    monkeypatch.setattr(github, "get_pr", lambda r, num: {"state": "closed", "merged": True})
    assert automerge.close_landed_pr_questions() == 1
    got = db.get_question(q["id"])
    assert got["status"] == "answered" and "PR merged" in got["answer"]
    assert len(wh.calls) == n  # closing wakes nobody
    monkeypatch.setattr(github, "get_pr", lambda r, num: {"state": "closed", "merged": False})
    q2 = db.create_lucy_question("personal", "lara", "또?", None, tid, "menkinds/fixer", PR)
    automerge.close_landed_pr_questions()
    assert "PR closed" in db.get_question(q2["id"])["answer"]
