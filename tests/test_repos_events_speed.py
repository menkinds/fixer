"""/repos reads only the database, searches by name before paging. /events groups repeated rows."""
import re

from app import automerge, db, events, github
from tests.test_automerge import fake  # noqa: F401
from tests.test_mcp_dispatch import client, env, hook, make  # noqa: F401


def names(html):
    return re.findall(r'<strong>(menkinds/[^<]+)</strong>', html)


def seed(fake, n):  # noqa: F811
    fake.repos = [f"menkinds/r{i:03d}" for i in range(n)]
    automerge.refresh_github()


def test_get_repos_makes_no_github_call(client, fake, monkeypatch):  # noqa: F811
    seed(fake, 5)
    calls = []
    for name in ("list_repos", "has_pr_ci", "_request"):
        monkeypatch.setattr(github, name, lambda *a, **k: calls.append(name) or None)
    r = client.get("/repos")
    assert r.status_code == 200 and "menkinds/r004" in r.text
    assert client.get("/repos?q=r00&page=1").status_code == 200
    assert calls == []


def test_known_repos_reads_database_once_per_request(client, fake, monkeypatch):  # noqa: F811
    seed(fake, 3)
    n = []
    real = automerge.known_repos
    monkeypatch.setattr(automerge, "known_repos", lambda *a, **k: n.append(1) or real(*a, **k))
    client.get("/repos")
    assert len(n) == 1


def test_refresh_stores_ci_and_page_shows_it(client, fake):  # noqa: F811
    fake.repos = ["menkinds/yes", "menkinds/no"]
    fake.ci = {"menkinds/yes": True, "menkinds/no": False}
    res = automerge.refresh_github()
    assert res["repos"] == 2 and res["ci"] >= 2
    assert automerge.stored_ci("menkinds/no") is False and automerge.stored_ci("menkinds/yes") is True
    assert "감지: 없음" in client.get("/repos?q=menkinds/no").text


def test_empty_github_answer_keeps_stored_list(client, fake):  # noqa: F811
    seed(fake, 3)
    fake.repos = []
    automerge.refresh_github()
    assert len(automerge.stored_github_repos()) == 3


def test_search_filters_before_paging_and_keeps_q(client, fake):  # noqa: F811
    fake.repos = [f"menkinds/fix{i:03d}" for i in range(150)] + [f"menkinds/other{i}" for i in range(30)]
    automerge.refresh_github()
    p1 = client.get("/repos?q=FIX").text  # case-insensitive
    assert len(names(p1)) == 100 and all("fix" in n.lower() for n in names(p1))
    assert 'href="/repos?q=FIX&amp;page=2"' in p1 and 'data-lucide="chevron-right"' in p1
    p2 = client.get("/repos?q=FIX&page=2").text
    assert len(names(p2)) == 51  # 150 + menkinds/fixer (a default repo)
    assert 'href="/repos?q=FIX"' in p2 and 'data-lucide="chevron-left"' in p2
    assert 'name="q" value="FIX"' in p2
    assert "other" not in p2
    assert "맞는 저장소가 없습니다" in client.get("/repos?q=zzzz").text


def test_101_repos_two_pages(client, fake):  # noqa: F811
    fake.repos = [f"menkinds/z{i:03d}" for i in range(99)]  # + fixer + parts = 101
    automerge.refresh_github()
    p1 = client.get("/repos").text
    assert len(names(p1)) == 100 and re.search(r'class="pg-text"[^>]*>1 / 2<', p1)
    assert len(names(client.get("/repos?page=2").text)) == 1


def test_save_redirect_keeps_q_and_page(client, fake):  # noqa: F811
    r = client.post("/repos", data={"repo": "menkinds/other", "q": "oth", "page": "2"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/repos?q=oth&page=2"
    r = client.post("/repos", data={"repo": "menkinds/other", "q": "oth"}, follow_redirects=False)
    assert r.headers["location"] == "/repos?q=oth"
    r = client.post("/repos", data={"repo": "menkinds/other"}, follow_redirects=False)
    assert r.headers["location"] == "/repos"


def test_events_group_repeated_rows(client):  # noqa: F811
    for _ in range(3):
        events.record("other", "info", note="same title", notify=False)
    events.record("other", "info", note="different", notify=False)
    events.record("other", "info", note="same title", notify=False)  # not next to the first three: stays apart
    page = client.get("/events").text
    assert page.count("×3") == 1 and "×4" not in page
    assert page.count('<details class="grp"') == 1
    assert page.count("same title") == 2  # one grouped card + the separate one


def test_events_group_function_splits_on_task_kind_day():
    base = {"day": "2026-12-01", "task_id": "t1", "kind": "k", "result": "info", "note": "n"}
    rows = [dict(base), dict(base), {**base, "task_id": "t2"}, {**base, "day": "2026-12-02"}, {**base, "kind": "j"}]
    assert [x["n"] for x in events.group_events(rows)] == [2, 1, 1, 1]


def test_events_101_two_pages_and_tag_chips(client):  # noqa: F811
    for i in range(101):
        events.record("other", "info", note=f"UNIQ-{i}", notify=False, tags="alpha" if i == 0 else None)
    p1 = client.get("/events").text
    assert len(re.findall(r"UNIQ-\d+", p1)) == 100
    assert re.search(r'class="pg-text"[^>]*>1 / 2<', p1) and 'data-lucide="chevron-right"' in p1
    assert 'href="/events?tag=alpha"' in p1 and 'class="chips hscroll"' in p1
    assert len(re.findall(r"UNIQ-\d+", client.get("/events?page=2").text)) == 1


def test_events_indexes_exist(client):  # noqa: F811
    conn = db.connect()
    try:
        idx = {r[1] for r in conn.execute("PRAGMA index_list(events)")}
    finally:
        conn.close()
    assert {"idx_events_created", "idx_events_tags", "idx_events_task"} <= idx


def _close(env, tid):  # noqa: F811
    import sqlite3
    c = sqlite3.connect(env / "fixer.db")
    c.execute("UPDATE tasks SET status = 'done' WHERE id = ?", (tid,))
    c.commit()
    c.close()


def test_deleted_repo_with_only_finished_tasks_leaves_the_list(client, fake, env):  # noqa: F811
    """A repo gone from GitHub stays only while it has open work; old finished tasks do not keep it."""
    fake.repos = ["menkinds/live"]
    automerge.refresh_github()
    _close(env, make(client, repo="menkinds/gone"))
    make(client, repo="menkinds/busy")  # open task, repo also gone from GitHub
    repos = automerge.known_repos()
    assert "menkinds/gone" not in repos
    assert "menkinds/busy" in repos and "menkinds/live" in repos
    assert "menkinds/gone" not in names(client.get("/repos?q=gone").text)


def test_without_github_list_every_task_repo_stays(client, fake, env):  # noqa: F811
    _close(env, make(client, repo="menkinds/old"))
    assert "menkinds/old" in automerge.known_repos()
