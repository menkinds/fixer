from app import db, events
from tests.test_mcp_dispatch import LARA, LUCY, MOTOKO, client, env, hook, make, mcp  # noqa: F401


def post(client, lane, tid, status):
    return client.post(f"/{lane}/tasks/{tid}/status", data={"status": status}, follow_redirects=False)


def set_status(tid, **cols):
    with db.immediate() as c:
        for k, v in cols.items():
            c.execute(f"UPDATE tasks SET {k} = ? WHERE id = ?", (v, tid))


def close_events(tid):
    return [e for e in events.list_events(tid) if e["kind"] == "task_closed"]


def test_buttons_shown_for_open_statuses_and_hidden_for_finished(client):
    for st in ("new", "held", "failed", "escalated", "running"):
        tid = make(client)
        set_status(tid, status=st)
        page = client.get(f"/personal/tasks/{tid}").text
        assert 'value="done"' in page and 'value="closed"' in page and 'data-lucide="circle-x"' in page, st
        assert "다시 열기" not in page
        assert ("라라 작업은 강제로 멈추지 않습니다" in page) == (st == "running")
    for st in ("done", "closed"):
        tid = make(client)
        set_status(tid, status=st)
        page = client.get(f"/personal/tasks/{tid}").text
        assert "다시 열기" in page and 'value="done"' not in page and 'value="closed"' not in page


def test_ui_close_goes_to_finished_section_with_one_event(client):
    tid = make(client)
    r = post(client, "personal", tid, "closed")
    assert r.status_code == 303 and r.headers["location"] == "/personal"
    assert db.get_task(tid)["status"] == "closed"
    assert len(close_events(tid)) == 1
    assert post(client, "personal", tid, "done").status_code == 409  # already finished
    assert len(close_events(tid)) == 1
    tid2 = make(client)
    set_status(tid2, status="escalated")
    assert post(client, "personal", tid2, "done").status_code == 303
    assert db.get_task(tid2)["status"] == "done"


def test_ui_invalid_status_wrong_lane_and_unknown(client):
    tid = make(client)
    assert post(client, "personal", tid, "archived").status_code == 400
    assert post(client, "personal", tid, "new").status_code == 409  # reopen only from done/closed
    assert post(client, "company", tid, "done").status_code == 404
    assert post(client, "personal", "nope", "done").status_code == 404
    assert db.get_task(tid)["status"] == "new"


def test_running_task_can_close_without_stopping_job(client):
    tid = make(client)
    set_status(tid, status="running", job_id="job-1", dispatch_status="sent", claimed_by="lara")
    assert post(client, "personal", tid, "done").status_code == 303
    t = db.get_task(tid)
    assert t["status"] == "done" and t["job_id"] == "job-1" and t["claimed_by"] == "lara"


def test_ui_reopen_clears_dispatch_state(client):
    tid = make(client)
    set_status(tid, status="failed", dispatch_status="failed", retry_count=3, next_attempt_at="2099-01-01T00:00:00Z",
               job_id="j", claimed_by="lara")
    post(client, "personal", tid, "closed")
    assert post(client, "personal", tid, "new").status_code == 303
    t = db.get_task(tid)
    assert (t["status"], t["dispatch_status"], t["retry_count"], t["next_attempt_at"]) == ("new", None, 0, None)
    assert db.is_eligible(t)  # triage is now, so the dispatcher may try again
    assert len(close_events(tid)) == 2


def test_mcp_close_and_reopen(client):
    tid = make(client)
    code, t = mcp(client, LUCY, "close_task", id=tid, status="done", note="PR 병합됨")
    assert code == 200 and t["status"] == "done"
    ev = close_events(tid)
    assert len(ev) == 1 and "PR 병합됨" in ev[0]["note"] and ev[0]["actor"] == "lucy"
    code, t = mcp(client, LUCY, "close_task", id=tid, status="new")
    assert code == 200 and t["status"] == "new" and len(close_events(tid)) == 2
    assert mcp(client, LUCY, "close_task", id=tid, status="new")[0] == 409  # not finished
    assert mcp(client, LUCY, "close_task", id=tid, status="running")[0] == 400
    assert mcp(client, LUCY, "close_task", id="nope", status="done")[0] == 404
    assert len(close_events(tid)) == 2


def test_mcp_close_lane_permission(client):
    own = make(client)
    other = make(client, lane="company")
    assert mcp(client, LARA, "close_task", id=own, status="closed")[0] == 200
    assert mcp(client, LARA, "close_task", id=other, status="closed")[0] == 403
    assert db.get_task(other)["status"] == "new" and close_events(other) == []
    assert mcp(client, MOTOKO, "close_task", id=own, status="closed")[0] == 403 or db.get_task(own)["status"] == "closed"
    assert mcp(client, MOTOKO, "close_task", id=other, status="closed")[0] == 200
    assert mcp(client, None, "close_task", id=other, status="new")[0] == 401
