from app import db, events, tachikoma
from tests.test_close_task import set_status
from tests.test_mcp_dispatch import LARA, LUCY, MOTOKO, client, env, hook, make, mcp  # noqa: F401


def post(client, lane, tid):
    return client.post(f"/{lane}/tasks/{tid}/resend", follow_redirects=False)


def resend_events(tid):
    return [e for e in events.list_events(tid) if e["kind"] == "other" and "다시 보내기" in (e["note"] or "")]


def fail(tid, **extra):
    set_status(tid, status="escalated", dispatch_status="failed", retry_count=3, next_attempt_at="2099-01-01T00:00:00Z",
               dispatch_note="hook call failed: HTTPError 400", job_id="j", claimed_by="lara", **extra)


def test_button_visibility(client):
    shown = [("escalated", None), ("failed", None), ("new", "failed"), ("held", "failed")]
    for st, ds in shown:
        tid = make(client)
        set_status(tid, status=st, dispatch_status=ds)
        assert "다시 보내기" in client.get(f"/personal/tasks/{tid}").text, (st, ds)
    for st in ("running", "queued", "done", "closed", "new"):
        tid = make(client)
        set_status(tid, status=st)
        page = client.get(f"/personal/tasks/{tid}").text
        assert "다시 보내기" not in page, st
    tid = make(client)
    set_status(tid, status="running", dispatch_status="failed")
    assert "다시 보내기" not in client.get(f"/personal/tasks/{tid}").text


def test_ui_resend_resets_and_dispatcher_picks_up(client):
    tid = make(client)
    fail(tid)
    assert not db.is_eligible(db.get_task(tid))
    before = db.get_task(tid)
    r = post(client, "personal", tid)
    assert r.status_code == 303
    t = db.get_task(tid)
    assert (t["status"], t["dispatch_status"], t["retry_count"], t["next_attempt_at"], t["dispatch_note"],
            t["job_id"]) == ("new", None, 0, None, None, None)
    assert (t["title"], t["body"], t["prompt"], t["repo"], t["base"], t["timeout_min"]) == \
           (before["title"], before["body"], before["prompt"], before["repo"], before["base"], before["timeout_min"])
    assert t["triage"] == "now" and db.is_eligible(t)
    assert t["id"] in [x["id"] for x in db.list_eligible("personal")]
    assert len(resend_events(tid)) == 1


def test_empty_triage_becomes_now(client):
    tid = make(client)
    fail(tid)
    set_status(tid, triage=None)
    db.resend_task(tid)
    assert db.get_task(tid)["triage"] == "now"


def test_ui_rejected_statuses_and_lane(client):
    for st in ("running", "queued", "done", "closed", "new"):
        tid = make(client)
        set_status(tid, status=st)
        assert post(client, "personal", tid).status_code == 409, st
        assert db.get_task(tid)["status"] == st and resend_events(tid) == []
    tid = make(client)
    fail(tid)
    assert post(client, "company", tid).status_code == 404
    assert post(client, "personal", "nope").status_code == 404


def test_mcp_resend(client):
    tid = make(client)
    fail(tid)
    code, t = mcp(client, LUCY, "resend_task", id=tid)
    assert code == 200 and t["status"] == "new" and t["dispatch_status"] is None and t["retry_count"] == 0
    ev = resend_events(tid)
    assert len(ev) == 1 and ev[0]["actor"] == "lucy"
    assert db.is_eligible(db.get_task(tid))
    assert mcp(client, LUCY, "resend_task", id=tid)[0] == 409  # now plain new
    assert mcp(client, LUCY, "resend_task", id="nope")[0] == 404


def test_mcp_rejected_statuses(client):
    for st in ("running", "queued", "done", "closed"):
        tid = make(client)
        set_status(tid, status=st, dispatch_status="failed")
        assert mcp(client, LUCY, "resend_task", id=tid)[0] == 409, st
        assert resend_events(tid) == []


def test_mcp_lane_permission(client):
    own, other = make(client), make(client, lane="company")
    fail(own)
    fail(other)
    assert mcp(client, LARA, "resend_task", id=other)[0] == 403
    assert db.get_task(other)["status"] == "escalated" and resend_events(other) == []
    assert mcp(client, LARA, "resend_task", id=own)[0] == 200
    assert mcp(client, MOTOKO, "resend_task", id=other)[0] == 200
    assert mcp(client, None, "resend_task", id=other)[0] == 401
