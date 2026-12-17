"""Miu-first routing of Lucy webhook events: switch, first send, shared claim, fallback, escalation, polling."""

from datetime import datetime, timedelta, timezone

import pytest

from app import db, events, lucy_webhook, oauth
from tests.test_agents import MUSE  # noqa: F401
from tests.test_flow import WH_SECRET, end_job, on, webhook_on, wh  # noqa: F401
from tests.test_hermes import HERMES, FakeHermes  # noqa: F401
from tests.test_mcp_dispatch import LUCY, client, env, hook, make, mcp  # noqa: F401


@pytest.fixture(autouse=True)
def tokens(monkeypatch):
    monkeypatch.setenv("FIXER_HERMES_TOKEN", HERMES)
    monkeypatch.setenv("FIXER_OAUTH_ALLOWED_EMAILS", "owner@example.test")
    oauth.REGISTER_LIMIT.reset()
    oauth.TOKEN_LIMIT.reset()


@pytest.fixture
def muse_wh():
    h = FakeHermes()
    yield h
    h.close()


def miu_on(monkeypatch, muse_wh=None):
    monkeypatch.setenv("FIXER_MIU_FIRST_EVENTS", "1")
    if muse_wh is not None:
        monkeypatch.setenv("FIXER_MUSE_WEBHOOK_URL", muse_wh.url)
        monkeypatch.setenv("FIXER_MUSE_WEBHOOK_SECRET", "fake-muse-secret")
    else:
        monkeypatch.setenv("FIXER_PENDING_PUBLIC_AGENTS", "muse")


def q(i="q1", lane="personal", task_id=None):
    return {"id": i, "title": "t", "agent": "lara", "lane": lane, "task_id": task_id}


def eid(i="q1"):
    return f"question_asked:{i}"


def age(event_id, minutes=60):
    old = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    with db.immediate() as conn:
        conn.execute("UPDATE lucy_events SET muse_sent_at = ?, last_sent_at = ? WHERE event_id = ?",
                     (old, old, event_id))


def test_switch_off_everything_goes_to_lucy(client, env, wh, muse_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    monkeypatch.setenv("FIXER_MUSE_WEBHOOK_URL", muse_wh.url)
    monkeypatch.setenv("FIXER_MUSE_WEBHOOK_SECRET", "s")
    lucy_webhook.notify_question_asked(q())
    assert [c["body"]["event_id"] for c in wh.calls] == [eid()] and muse_wh.calls == []
    assert db.get_lucy_event(eid())["first_to"] is None


def test_switch_on_but_miu_not_set_up_goes_to_lucy(client, env, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    monkeypatch.setenv("FIXER_MIU_FIRST_EVENTS", "1")
    lucy_webhook.notify_question_asked(q())
    assert len(wh.calls) == 1


def test_personal_job_ended_goes_to_miu_only(client, env, hook, wh, on, muse_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    miu_on(monkeypatch, muse_wh)
    tid = end_job(client, hook, on)
    assert wh.calls == []
    assert len(muse_wh.calls) == 1
    body = muse_wh.calls[0]["body"]
    assert body["first"] == "muse" and body["event_id"] == f"job_ended:{tid}:job-1:needs_review"
    assert muse_wh.calls[0]["headers"]["Authorization"] == "Bearer fake-muse-secret"
    assert db.get_lucy_event(body["event_id"])["first_to"] == "muse"


def test_company_lane_goes_to_lucy(client, env, wh, muse_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    miu_on(monkeypatch, muse_wh)
    lucy_webhook.notify_question_asked(q("c1", lane="company"))
    assert len(wh.calls) == 1 and muse_wh.calls == []


def test_unknown_lane_follows_task(client, env, wh, muse_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    miu_on(monkeypatch, muse_wh)
    personal = make(client)
    company = make(client, lane="company", repo=None)
    lucy_webhook.notify_owner_answered({"id": "a1", "title": "t", "task_id": personal, "answer": "x"})
    lucy_webhook.notify_owner_answered({"id": "a2", "title": "t", "task_id": company, "answer": "x"})
    lucy_webhook.notify_owner_answered({"id": "a3", "title": "t", "task_id": None, "answer": "x"})
    assert [c["body"]["event_id"] for c in muse_wh.calls] == ["owner_answered:a1"]
    assert [c["body"]["event_id"] for c in wh.calls] == ["owner_answered:a2", "owner_answered:a3"]


def test_muse_webhook_failure_goes_to_lucy(client, env, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    bad = FakeHermes(status=500)
    try:
        miu_on(monkeypatch, bad)
        lucy_webhook.notify_question_asked(q())
    finally:
        bad.close()
    assert len(bad.calls) == lucy_webhook.MUSE_TRIES
    assert [c["body"]["event_id"] for c in wh.calls] == [eid()]
    assert wh.calls[0]["body"]["escalated_from"] == "miu"
    assert db.lucy_event_stage(db.get_lucy_event(eid())) == "lucy"
    assert any("미우 웹훅 실패" in (e["note"] or "") and e["actor"] == "tachikoma" for e in events.list_events())


def test_no_muse_webhook_polls_and_sends_nothing(client, env, wh, MUSE, monkeypatch):
    webhook_on(monkeypatch, wh)
    miu_on(monkeypatch)
    lucy_webhook.notify_question_asked(q())
    assert wh.calls == []
    code, out = mcp(client, MUSE, "list_pending_events")
    assert code == 200 and [r["event_id"] for r in out] == [eid()] and out[0]["stage"] == "muse"
    assert out[0]["payload"]["question_id"] == "q1" and out[0]["kind"] == "question_asked"


def test_miu_claim_stops_fallback_and_resend(client, env, wh, muse_wh, MUSE, monkeypatch):
    webhook_on(monkeypatch, wh)
    miu_on(monkeypatch, muse_wh)
    lucy_webhook.notify_question_asked(q())
    assert mcp(client, MUSE, "claim_event", event_id=eid())[0] == 200
    age(eid())
    assert lucy_webhook.miu_timeout_pass() == 0 and lucy_webhook.resend_pass() == 0
    assert wh.calls == []
    code, _ = mcp(client, LUCY, "claim_event", event_id=eid())
    assert code == 409  # Miu claimed, not escalated


def real_q():
    return db.create_lucy_question("personal", "lara", "real question", None, None, None, None)


def test_timeout_falls_back_once(client, env, wh, muse_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    miu_on(monkeypatch, muse_wh)
    rq = real_q()
    lucy_webhook.notify_question_asked(rq)
    assert db.get_lucy_event(eid(rq["id"]))["first_to"] == "muse"
    assert lucy_webhook.resend_pass() == 0 and lucy_webhook.miu_timeout_pass() == 0  # too early
    age(eid(rq['id']))
    assert lucy_webhook.resend_pass() == 0  # Miu stage is never resent to Lucy
    assert lucy_webhook.miu_timeout_pass() == 1 and lucy_webhook.miu_timeout_pass() == 0
    assert [c["body"]["event_id"] for c in wh.calls] == [eid(rq['id'])]
    assert sum(1 for e in events.list_events() if "맡지 않아" in (e["note"] or "")) == 1
    assert mcp(client, LUCY, "claim_event", event_id=eid(rq['id']))[0] == 200


def test_miu_escalates_lucy_claims_miu_cannot(client, env, wh, muse_wh, MUSE, monkeypatch):
    webhook_on(monkeypatch, wh)
    miu_on(monkeypatch, muse_wh)
    lucy_webhook.notify_question_asked(q())
    assert mcp(client, MUSE, "escalate_event_to_lucy", event_id=eid())[0] == 400  # note required
    assert mcp(client, MUSE, "claim_event", event_id=eid())[0] == 200
    code, out = mcp(client, MUSE, "escalate_event_to_lucy", event_id=eid(), note="판단이 필요해요")
    assert code == 200 and out["escalated"]
    assert mcp(client, MUSE, "escalate_event_to_lucy", event_id=eid(), note="again")[0] == 409
    assert [c["body"]["event_id"] for c in wh.calls] == [eid()]
    assert wh.calls[0]["body"]["escalated_from"] == "miu" and wh.calls[0]["body"]["escalate_note"] == "판단이 필요해요"
    assert mcp(client, MUSE, "claim_event", event_id=eid())[0] == 409
    code, out = mcp(client, LUCY, "claim_event", event_id=eid())
    assert code == 200 and out["claimed_by"] == "lucy"
    assert mcp(client, LUCY, "claim_event", event_id=eid())[0] == 409
    assert mcp(client, MUSE, "escalate_event_to_lucy", event_id="nope", note="x")[0] == 404


def test_escalate_only_muse_and_not_someone_elses_claim(client, env, wh, muse_wh, MUSE, monkeypatch):
    webhook_on(monkeypatch, wh)
    miu_on(monkeypatch, muse_wh)
    lucy_webhook.notify_question_asked(q())
    assert mcp(client, LUCY, "escalate_event_to_lucy", event_id=eid(), note="x")[0] == 403
    assert mcp(client, LUCY, "claim_event", event_id=eid())[0] == 200  # Lucy may claim a Miu-stage event
    assert mcp(client, MUSE, "escalate_event_to_lucy", event_id=eid(), note="x")[0] == 409


def test_hermes_cannot_claim_miu_stage(client, env, wh, muse_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    miu_on(monkeypatch, muse_wh)
    lucy_webhook.notify_question_asked(q())
    assert mcp(client, HERMES, "claim_event", event_id=eid())[0] == 403
    assert db.get_lucy_event(eid())["claimed_by"] is None
    lucy_webhook.notify_question_asked(q("q2"), direct=True)  # Lucy stage: Hermes is unchanged
    assert db.get_lucy_event(eid("q2"))["first_to"] is None


def test_question_already_past_muse_goes_to_lucy_directly(client, env, wh, muse_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    miu_on(monkeypatch, muse_wh)
    lucy_webhook.notify_question_asked(q(), direct=True)
    assert len(wh.calls) == 1 and muse_wh.calls == []


def test_list_pending_events_permissions(client, env, wh, muse_wh, MUSE, monkeypatch):
    webhook_on(monkeypatch, wh)
    miu_on(monkeypatch, muse_wh)
    lucy_webhook.notify_question_asked(q("a"))
    lucy_webhook.notify_question_asked(q("b"))
    mcp(client, MUSE, "escalate_event_to_lucy", event_id=eid("b"), note="x")
    lucy = mcp(client, LUCY, "list_pending_events")[1]
    assert {(r["event_id"], r["stage"]) for r in lucy} == {(eid("a"), "muse"), (eid("b"), "lucy")}
    assert [r["event_id"] for r in mcp(client, MUSE, "list_pending_events")[1]] == [eid("a")]
    assert mcp(client, HERMES, "list_pending_events")[0] == 403
    from tests.test_mcp_dispatch import LARA
    assert mcp(client, LARA, "list_pending_events")[0] == 403


def test_old_rows_behave_as_before(client, env, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    lucy_webhook.notify_question_asked(q())
    row = db.get_lucy_event(eid())
    assert row["first_to"] is None and db.lucy_event_stage(row) == "lucy"
