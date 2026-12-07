from app import db
from tests.test_close_task import set_status
from tests.test_mcp_dispatch import LARA, LUCY, MOTOKO, client, env, hook, make, mcp  # noqa: F401


def revs(tid):
    return db.list_revisions_range(tid)["revisions"]


def test_append_adds_header_and_keeps_old_text(client):
    tid = make(client, body="원래 내용")
    code, t = mcp(client, LUCY, "update_task", id=tid, append_note="메모 하나")
    assert code == 200
    assert t["body"].startswith("원래 내용\n\n[lucy 20")
    assert " KST]\n메모 하나" in t["body"]
    r = revs(tid)
    assert r[0]["field"] == "body" and r[0]["actor"] == "lucy" and r[0]["old_value"] == "원래 내용"


def test_append_on_empty_body(client):
    tid = make(client)
    _, t = mcp(client, LARA, "update_task", id=tid, append_note="첫 메모")
    assert t["body"].startswith("[lara ") and t["body"].endswith("\n첫 메모")


def test_mcp_body_replace_rejected(client):
    tid = make(client, body="원래 내용")
    code, e = mcp(client, LUCY, "update_task", id=tid, body="짧은 것")
    assert code == 400 and "append_note" in str(e)
    assert db.get_task(tid)["body"] == "원래 내용" and revs(tid) == []


def test_confirm_without_old_text_rejected(client):
    tid = make(client, body="원래 내용")
    code, e = mcp(client, LUCY, "update_task", id=tid, body="다른 내용", replace_body_confirm=True)
    assert code == 400 and "append_note" in str(e)
    assert db.get_task(tid)["body"] == "원래 내용"


def test_confirm_keeping_old_text_works(client):
    tid = make(client, body="원래 내용")
    code, t = mcp(client, LUCY, "update_task", id=tid, body="원래 내용\n추가", replace_body_confirm=True)
    assert code == 200 and t["body"] == "원래 내용\n추가"
    assert revs(tid)[0]["new_value"] == "원래 내용\n추가"


def test_prompt_replace_blocked_while_running_and_kept_in_history(client):
    tid = make(client, prompt="옛 지시")
    code, t = mcp(client, LUCY, "update_task", id=tid, prompt="새 지시")
    assert code == 200 and t["prompt"] == "새 지시"
    assert revs(tid)[0]["old_value"] == "옛 지시"
    set_status(tid, status="running")
    code, e = mcp(client, LUCY, "update_task", id=tid, prompt="또 새 지시")
    assert code == 409 and db.get_task(tid)["prompt"] == "새 지시"


def test_every_field_change_writes_revision(client):
    tid = make(client, repo="menkinds/fixer")
    mcp(client, LUCY, "update_task", id=tid, title="새 제목", repo="menkinds/other", triage="later")
    fields = {r["field"] for r in revs(tid)}
    assert {"title", "repo", "triage"} <= fields
    n = len(revs(tid))
    mcp(client, LUCY, "update_task", id=tid, title="새 제목")  # no change, no row
    assert len(revs(tid)) == n


def test_get_task_history(client):
    tid = make(client, body="a")
    mcp(client, LUCY, "update_task", id=tid, append_note="b")
    mcp(client, LUCY, "update_task", id=tid, title="T2")
    code, h = mcp(client, LUCY, "get_task_history", id=tid)
    assert code == 200 and h["total"] == 2 and h["revisions"][0]["field"] == "title"
    assert mcp(client, LARA, "get_task_history", id=tid)[0] == 200
    assert mcp(client, LARA, "get_task_history", id="nope")[0] == 404


def test_close_task_note_appended_to_body(client):
    tid = make(client, body="본문")
    code, t = mcp(client, LUCY, "close_task", id=tid, status="done", note="PR 병합됨")
    assert code == 200
    body = db.get_task(tid)["body"]
    assert body.startswith("본문\n\n[lucy ") and body.endswith("\nPR 병합됨")
    assert db.get_task(tid)["status"] == "done"


def test_ui_body_edit_free_and_writes_history(client):
    tid = make(client, body="원래 내용")
    r = client.post(f"/personal/tasks/{tid}", data={"title": "Fix it", "body": "완전히 새 내용", "triage": "now",
                    "repo": "menkinds/fixer", "prompt": "", "timeout_min": "", "base": ""}, follow_redirects=False)
    assert r.status_code == 303 and db.get_task(tid)["body"] == "완전히 새 내용"
    rv = revs(tid)
    assert rv[0]["field"] == "body" and rv[0]["actor"] == "owner" and rv[0]["old_value"] == "원래 내용"
    page = client.get(f"/personal/tasks/{tid}").text
    assert "변경 이력" in page and 'data-lucide="history"' in page


def test_history_page_paginates(client):
    tid = make(client)
    for i in range(101):
        db.update_task(tid, {"title": f"t{i}"})
    p1 = client.get(f"/personal/tasks/{tid}").text
    assert "1 / 2" in p1
    p2 = client.get(f"/personal/tasks/{tid}?rp=2").text
    assert "2 / 2" in p2
