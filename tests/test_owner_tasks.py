"""Owner-only tasks (주인 결정): dispatcher, list tab, 질문함 list, answer, migration, lanes."""
import re
import sqlite3

from app import db, tachikoma
from tests.test_flow import WH_SECRET, webhook_on, wh  # noqa: F401
from tests.test_mcp_dispatch import LARA, LUCY, MOTOKO, client, env, hook, mcp  # noqa: F401
from tests.test_telegram import on  # noqa: F401


def owner_task(client, lane="personal", title="[주인 할 일] .env에 키 넣기", **kw):
    code, t = mcp(client, LUCY, "create_task", lane=lane, title=title, owner_only=True, **kw)
    assert code == 200, t
    return t


def test_dispatcher_never_sends_owner_task(client, hook, on):
    t = owner_task(client, repo="menkinds/fixer", prompt="do it", triage="now")
    assert t["owner_only"] is True and t["status"] == "new"
    assert not db.is_eligible(db.get_task(t["id"]))
    assert tachikoma.run_pass() == 0
    assert hook.calls == []
    assert db.get_task(t["id"])["status"] == "new"
    with db.connect() as c:
        c.execute("UPDATE tasks SET status = 'approved' WHERE id = ?", (t["id"],))
    assert db.list_eligible("personal") == []
    assert tachikoma.run_pass() == 0 and hook.calls == []
    try:
        db.claim_task(t["id"], "lara")
        raise AssertionError("claim must fail")
    except db.TaskError as e:
        assert e.code == 409


def test_owner_tab_not_held_tab(client):
    t = owner_task(client, triage="later")
    assert db.get_task(t["id"])["status"] == "held"
    held = db.create_task("personal", "plain held", triage="later")
    html = client.get("/inbox").text
    sec = {k: re.search(rf'<details class="sec" id="sec-{k}".*?</details>', html, re.S).group(0)
           for k in ("owner", "held")}
    assert "[주인 할 일]" in sec["owner"] and "plain held" not in sec["owner"]
    assert "plain held" in sec["held"] and "[주인 할 일]" not in sec["held"]
    assert "주인 결정 (1)" in sec["owner"]
    assert html.index('id="sec-owner"') < html.index('id="sec-held"')
    assert 'aria-label="주인 결정 1"' in html
    assert held["id"] in sec["held"]


def test_owner_tab_pages_100(client):
    for i in range(101):
        db.create_task("personal", f"o{i}", owner_only=True)
    assert "주인 결정 (101)" in client.get("/inbox").text
    r2 = client.get("/inbox?page_owner=2").text
    sec = re.search(r'<details class="sec" id="sec-owner".*?</details>', r2, re.S).group(0)
    assert sec.count('class="card"') == 1


def test_owner_task_in_question_inbox(client):
    t = owner_task(client)
    q = db.create_owner_question("정말 지울까?", None, None, None, None)
    html = client.get("/questions?to=owner").text
    assert f'data-owner-task="{t["id"]}"' in html and f'/personal/tasks/{t["id"]}' in html
    assert q["title"] in html and "작업" in html
    assert f'/questions/owner-task/{t["id"]}/answer' in html
    assert client.get("/questions?to=lucy").status_code == 200
    rows, total = db.page_owner_inbox(1)
    assert total == 2 and {r.get("kind") for r in rows} == {"task", None}


def test_answer_task_from_inbox(client, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    t = owner_task(client, body="원래 본문")
    r = client.post(f"/questions/owner-task/{t['id']}/answer", data={"answer": "키 넣었음"}, follow_redirects=False)
    assert r.status_code == 303
    after = db.get_task(t["id"])
    assert after["status"] == "done"
    assert after["body"].startswith("원래 본문") and "키 넣었음" in after["body"] and "[owner " in after["body"]
    assert len(wh.calls) == 1
    b = wh.calls[0]["body"]
    assert b["event"] == "owner_answered" and b["task_id"] == t["id"] and b["answer"] == "키 넣었음"
    assert b["owner_task"] is True
    assert db.count_owner_inbox() == 0
    assert f'data-owner-task="{t["id"]}"' not in client.get("/questions?to=owner").text
    assert client.post(f"/questions/owner-task/{t['id']}/answer", data={"answer": "x"}).status_code == 409
    plain = db.create_task("personal", "plain")
    assert client.post(f"/questions/owner-task/{plain['id']}/answer", data={"answer": "x"}).status_code == 404
    assert len(wh.calls) == 1


def test_mark_done_without_note(client):
    t = owner_task(client)
    client.post(f"/questions/owner-task/{t['id']}/answer", data={"answer": ""})
    after = db.get_task(t["id"])
    assert after["status"] == "done" and after["body"] is None


def test_update_task_sets_mark(client):
    t = mcp(client, LUCY, "create_task", lane="personal", title="x")[1]
    assert t["owner_only"] is False
    assert mcp(client, LUCY, "update_task", id=t["id"], owner_only=True)[1]["owner_only"] is True
    assert mcp(client, LUCY, "update_task", id=t["id"], owner_only="false")[0] == 400
    assert mcp(client, LUCY, "update_task", id=t["id"], owner_only=False)[1]["owner_only"] is False
    tools = client.post("/mcp", headers={"Authorization": f"Bearer {LUCY}"},
                        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).json()["result"]["tools"]
    ct = next(x for x in tools if x["name"] == "create_task")
    assert "owner_only" in ct["inputSchema"]["properties"] and "owner_only" in ct["description"]


def test_migration_twice(client):
    a = db.create_task("personal", "[주인 할 일] A", triage="later")
    b = db.create_task("company", "[주인 할 일] B")
    done = db.create_task("personal", "[주인 할 일] C done")
    closed = db.create_task("personal", "[주인 할 일] D closed")
    other = db.create_task("personal", "일반 [주인 할 일] 중간")
    db.set_task_status(done["id"], "done")
    db.set_task_status(closed["id"], "closed")
    before = {t["id"]: db.get_task(t["id"]) for t in (done, closed, other)}
    assert db.migrate_owner_tasks() == 2
    assert db.migrate_owner_tasks() == 0
    db.run_startup_migrations()
    assert db.get_task(a["id"])["owner_only"] and db.get_task(b["id"])["owner_only"]
    for tid, old in before.items():
        assert db.get_task(tid) == old and not old["owner_only"]
    assert not db.is_eligible(db.get_task(b["id"]))


def test_old_database_gets_column(env):
    db.init_db()
    with sqlite3.connect(db.db_path()) as c:
        c.execute("ALTER TABLE tasks DROP COLUMN owner_only")
    db.init_db()
    assert db.create_task("personal", "x", owner_only=True)["owner_only"] is True


def test_company_lane_does_not_see_personal_owner_task(client):
    p = owner_task(client, lane="personal")
    c = owner_task(client, lane="company", title="[주인 할 일] 회사")
    assert mcp(client, MOTOKO, "get_task", id=p["id"])[0] == 403
    assert [t["id"] for t in mcp(client, MOTOKO, "list_tasks")[1]] == [c["id"]]
    assert mcp(client, MOTOKO, "list_tasks", lane="personal")[0] == 403
    assert mcp(client, MOTOKO, "update_task", id=p["id"], owner_only=False)[0] == 403
    assert mcp(client, MOTOKO, "create_task", lane="personal", title="x", owner_only=True)[0] == 403
    assert mcp(client, LARA, "get_task", id=c["id"])[0] == 403
    from app import ui
    assert ui.open_question_badge("company") == "1" and ui.open_question_badge("personal") == "1"
    assert {x["lane"] for x in db.list_owner_tasks(("company",))} == {"company"}
