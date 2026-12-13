"""Task detail page: stale-form guard (rev), action block on top, collapsed long fields."""
import re

from app import db
from tests.test_mcp_dispatch import client, env, hook, make  # noqa: F401


def set_cols(tid, **cols):
    with db.immediate() as c:
        for k, v in cols.items():
            c.execute(f"UPDATE tasks SET {k} = ? WHERE id = ?", (v, tid))


def old_stamp(tid):
    set_cols(tid, updated_at="2026-01-01T00:00:00+00:00")
    return db.get_task(tid)["updated_at"]


def form(tid, rev=None, **kw):
    data = {"title": "T", "body": "typed body", "triage": "", "repo": "", "prompt": "typed prompt"}
    data.update(kw)
    if rev is not None:
        data["rev"] = rev
    return data


def post(client, tid, **data):
    return client.post(f"/personal/tasks/{tid}", data=data, follow_redirects=False)


def test_page_has_rev_field_with_updated_at(client):
    tid = make(client)
    r1 = old_stamp(tid)
    page = client.get(f"/personal/tasks/{tid}").text
    assert f'name="rev" value="{r1}"' in page


def test_stale_form_gets_409_and_keeps_note(client):
    tid = make(client)
    r1 = old_stamp(tid)
    db.update_task(tid, {}, actor="lucy", append_note="agent note")
    assert db.get_task(tid)["updated_at"] != r1
    r = post(client, tid, **form(tid, r1))
    assert r.status_code == 409
    assert "agent note" in db.get_task(tid)["body"]
    assert "다른 곳에서 먼저 바뀌었습니다. 입력한 내용은 아래에 그대로 있어요." in r.text
    assert 'role="alert"' in r.text and "typed body" in r.text and "agent note" in r.text
    assert "지금 저장된 값" in r.text and "그래도 덮어쓰기" in r.text and "새로고침해서 다시 열기" in r.text
    assert 'name="force"' in r.text and "white-space:pre-wrap" in r.text
    # the form keeps the old rev, so a plain save fails again
    assert f'name="rev" value="{r1}"' in r.text


def test_force_overwrites_and_writes_revision(client):
    tid = make(client)
    r1 = old_stamp(tid)
    db.update_task(tid, {}, actor="lucy", append_note="agent note")
    r = post(client, tid, **form(tid, r1), force="1")
    assert r.status_code == 303
    t = db.get_task(tid)
    assert t["body"] == "typed body" and t["prompt"] == "typed prompt"
    revs, _ = db.list_revisions(tid, "")
    assert any(x["field"] == "body" and "agent note" in (x["old_value"] or "") for x in revs)


def test_post_without_rev_saves(client):
    tid = make(client)
    old_stamp(tid)
    db.update_task(tid, {}, actor="lucy", append_note="n")
    r = post(client, tid, **form(tid))
    assert r.status_code == 303
    assert db.get_task(tid)["body"] == "typed body"


def test_two_quick_saves_second_gets_409(client):
    tid = make(client)
    rev = db.get_task(tid)["updated_at"]  # fresh page, no sleep between the saves
    assert post(client, tid, **form(tid, rev)).status_code == 303
    r = post(client, tid, **form(tid, rev, body="second"))
    assert r.status_code == 409
    assert db.get_task(tid)["body"] == "typed body"


def test_every_change_path_moves_updated_at(client):
    tid = make(client)
    for step in (
        lambda: db.update_task(tid, {}, actor="lucy", append_note="x"),
        lambda: db.update_task(tid, {"title": "other"}),
        lambda: db.set_task_status(tid, "closed"),
        lambda: db.set_task_status(tid, "new"),
        lambda: db.set_dispatch(tid, "waiting_limit", "note"),
        lambda: (set_cols(tid, status="running", updated_at="2026-01-01T00:00:00+00:00"), db.mark_sent(tid, "job1")),
    ):
        before = old_stamp(tid)
        step()  # the running-status setup of mark_sent runs before the stamp is read below
        assert db.get_task(tid)["updated_at"] != before


def test_expected_updated_at_db_level(client):
    tid = make(client)
    t = db.get_task(tid)
    try:
        db.update_task(tid, {"title": "x"}, expected_updated_at="nope")
        raise AssertionError("expected 409")
    except db.TaskError as e:
        assert e.code == 409
    assert db.get_task(tid)["title"] == t["title"]
    assert db.update_task(tid, {"title": "x"}, expected_updated_at=t["updated_at"])["title"] == "x"


def count(page, pattern):
    return len(re.findall(pattern, page))


def test_action_forms_once_and_before_images(client):
    for st, want in (("new", ("done", "closed")), ("done", ("new",))):
        tid = make(client)
        set_cols(tid, status=st)
        page = client.get(f"/personal/tasks/{tid}").text
        for v in ("done", "closed", "new"):
            assert count(page, rf'name="status" value="{v}"') == (1 if v in want else 0), (st, v)
        assert page.index('name="status"') < page.index("참고 이미지")
    tid = make(client)
    set_cols(tid, status="failed")
    page = client.get(f"/personal/tasks/{tid}").text
    assert count(page, r"/resend\"") == 1 and page.index("/resend") < page.index("참고 이미지")
    set_cols(tid, status="prep")
    page = client.get(f"/personal/tasks/{tid}").text
    assert count(page, r"/approve\"") == 1 and page.index("/approve") < page.index("참고 이미지")
    assert page.index('id="task-actions"') < page.index("저장소 대기") if "저장소 대기" in page else True


def test_prompt_details_open_for_new_closed_for_done(client):
    tid = make(client)
    set_cols(tid, prompt="some prompt", status="new")
    page = client.get(f"/personal/tasks/{tid}").text
    assert re.search(r'<details id="prompt-box" open>', page) and 'name="prompt"' in page
    set_cols(tid, status="done")
    page = client.get(f"/personal/tasks/{tid}").text
    assert '<details id="prompt-box">' in page and 'name="prompt"' in page
    set_cols(tid, prompt="")
    assert '<details id="prompt-box" open>' in client.get(f"/personal/tasks/{tid}").text


def test_sent_prompt_in_closed_details(client):
    tid = make(client)
    set_cols(tid, sent_prompt="SENT TEXT")
    page = client.get(f"/personal/tasks/{tid}").text
    assert '<details class="card" id="sent-prompt">' in page and "SENT TEXT" in page
