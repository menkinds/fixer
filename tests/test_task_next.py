import re

from app import db
from tests.test_mcp_dispatch import client, env, hook  # noqa: F401

NEXT = "/inbox?l=company&p=now&q=abc"


def _task(lane="company", title="abc task"):
    return db.create_task(lane, title, "", "now", None, "", "", "")


def _post(client, t, action, next_value=None, data=None):
    d = dict(data or {})
    if next_value is not None:
        d["next"] = next_value
    return client.post(f"/{t['lane']}/tasks/{t['id']}/{action}", data=d, follow_redirects=False)


def test_close_returns_to_list_with_message(client):
    t = _task()
    r = _post(client, t, "status", NEXT, {"status": "closed"})
    assert r.status_code == 303
    loc = r.headers["location"]
    path, _, qs = loc.partition("?")
    assert path == "/inbox"
    assert sorted(qs.split("&")) == sorted(["l=company", "p=now", "q=abc", "msg=closed"])
    assert "종료했습니다." in client.get(loc).text


def test_old_msg_replaced_and_codes(client):
    t = _task()
    loc = _post(client, t, "status", NEXT + "&msg=saved", {"status": "done"}).headers["location"]
    assert "msg=done" in loc and "msg=saved" not in loc
    t2 = _task(title="abc two")
    db.set_task_status(t2["id"], "done")
    assert "msg=reopened" in _post(client, t2, "status", NEXT, {"status": "new"}).headers["location"]


def test_edit_redirects_with_saved(client):
    t = _task()
    r = client.post(f"/company/tasks/{t['id']}", data={"title": "abc new", "triage": "now", "next": NEXT},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("msg=saved")
    assert r.headers["location"].startswith("/inbox?")


def test_unsafe_next_is_ignored(client):
    for bad in ("https://evil.example", "//evil.example", "/\\evil"):
        t = _task()
        r = _post(client, t, "status", bad, {"status": "closed"})
        assert r.headers["location"] == "/company"


def test_without_next_old_targets(client):
    t = _task()
    assert _post(client, t, "status", None, {"status": "closed"}).headers["location"] == "/company"
    t2 = _task(title="x2")
    r = client.post(f"/company/tasks/{t2['id']}", data={"title": "x2b"}, follow_redirects=False)
    assert r.headers["location"] == "/company"


def test_msg_unknown_shows_nothing(client):
    _task()
    base = client.get("/inbox").text
    evil = client.get("/inbox?msg=%3Cscript%3Ealert(1)%3C/script%3E").text
    assert "<script>alert" not in evil and "alert(1)" not in evil
    assert evil == base
    assert client.get("/inbox?msg=bogus").text == base
    assert "저장했습니다." in client.get("/inbox?msg=saved").text


def test_list_cards_and_task_page_carry_next(client):
    t = _task()
    html = client.get("/inbox?l=company&q=abc").text
    link = re.search(r'href="(/company/tasks/%s\?next=[^"]+)"' % t["id"], html).group(1)
    assert "/inbox%3Fl%3Dcompany%26q%3Dabc" in link
    page = client.get(link.replace("&amp;", "&")).text
    assert page.count('name="next" value="/inbox?l=company&amp;q=abc"') >= 4
    assert 'href="/inbox?l=company&amp;q=abc"' in page
    bad = client.get(f"/company/tasks/{t['id']}?next=//evil.example").text
    assert "evil.example" not in bad
