import json

from app import db
from tests.test_mcp_dispatch import LARA, LUCY, client, env, hook, mcp  # noqa: F401


def _seed(n=12):
    ids = []
    for i in range(n):
        lane = "company" if i % 4 == 0 else "personal"
        t = db.create_task(lane, f"task {i}", "b" * 5000, "now" if i % 3 == 0 else None)
        ids.append(t["id"])
    return ids


def test_list_returns_every_task_of_both_lanes_and_is_compact(client):
    ids = _seed()
    with db.connect() as c:
        c.execute("UPDATE tasks SET sent_prompt = ?", ("X" * 100000,))
    code, out = mcp(client, LUCY, "list_tasks")
    assert code == 200 and {t["id"] for t in out} == set(ids)
    assert all("sent_prompt" not in t and len(t["body"]) <= 201 for t in out)
    assert len(json.dumps(out)) < 20000  # was > 1 MB with sent_prompt
    assert db.get_task(ids[0])["sent_prompt"] == "X" * 100000  # get_task keeps full data


def test_filters_status_triage_q(client):
    ids = _seed()
    db.update_task(ids[1], {"title": "Needle here"})
    with db.connect() as c:
        c.execute("UPDATE tasks SET status = 'archived' WHERE id = ?", (ids[2],))
    assert [t["id"] for t in mcp(client, LUCY, "list_tasks", q="needle")[1]] == [ids[1]]
    assert [t["id"] for t in mcp(client, LUCY, "list_tasks", status="archived")[1]] == [ids[2]]
    now = mcp(client, LUCY, "list_tasks", triage="now")[1]
    assert now and all(t["triage"] == "now" for t in now)
    none = mcp(client, LUCY, "list_tasks", triage="none")[1]
    assert none and all(t["triage"] is None for t in none)
    assert mcp(client, LUCY, "list_tasks", status="bogus")[0] == 400


def test_paging_covers_all_without_overlap(client):
    ids = _seed()
    seen, cursor = [], None
    while True:
        args = {"limit": 5, **({"cursor": cursor} if cursor else {})}
        code, page = mcp(client, LUCY, "list_tasks", **args)
        assert code == 200 and page["total"] == 12
        seen += [t["id"] for t in page["tasks"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert sorted(seen) == sorted(ids)
    assert mcp(client, LUCY, "list_tasks", limit=0)[0] == 400
    assert mcp(client, LUCY, "list_tasks", cursor="x")[0] == 400


def test_lane_separation_kept(client):
    ids = _seed()
    code, out = mcp(client, LARA, "list_tasks")
    assert code == 200 and {t["lane"] for t in out} == {"personal"}
    assert len(out) == len([i for i in ids if db.get_task(i)["lane"] == "personal"])
    assert mcp(client, LARA, "list_tasks", lane="company")[0] == 403
