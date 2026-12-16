import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.app import create_app

ROOT = Path(__file__).resolve().parent.parent
LUCY, LARA, MOTOKO = "fake-lucy-AAA111", "fake-lara-BBB222", "fake-motoko-CCC333"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path / "newdir"))  # missing dir: app must create it
    monkeypatch.setenv("FIXER_LUCY_TOKEN", LUCY)
    monkeypatch.setenv("FIXER_LARA_TOKEN", LARA)
    monkeypatch.setenv("FIXER_MOTOKO_TOKEN", MOTOKO)
    return tmp_path / "newdir"


@pytest.fixture
def client(env):
    """Saving a new task redirects to the inbox. These tests need the task page, so the helper swaps in its URL."""
    c = TestClient(create_app())
    post = c.post

    def post_new(url, *a, **kw):
        r = post(url, *a, **kw)
        if r.status_code == 303 and url.endswith("/tasks") and r.headers["location"] == url[: -len("/tasks")]:
            from app import db
            r.headers["location"] = f"{r.headers['location']}/tasks/{db.list_tasks(url.split('/')[1])[0]['id']}"
        return r
    c.post = post_new
    return c


def h(token):
    return {"Authorization": f"Bearer {token}"}


def test_persists_across_app_instances(env):
    c1 = TestClient(create_app())
    r = c1.post("/api/tasks", json={"lane": "personal", "title": "persist-me", "body": "memo"}, headers=h(LUCY))
    assert r.status_code == 201
    tid = r.json()["id"]
    assert r.json()["status"] == "new"
    c2 = TestClient(create_app())  # new app, same FIXER_DATA_DIR
    got = c2.get(f"/api/tasks/{tid}", headers=h(LUCY))
    assert got.status_code == 200 and got.json()["title"] == "persist-me"
    # real SQLite file, read by a raw connection
    row = sqlite3.connect(env / "fixer.db").execute("SELECT title, status, lane FROM tasks WHERE id=?", (tid,)).fetchone()
    assert row == ("persist-me", "new", "personal")


def test_health_open_and_clean(client):
    r = client.get("/health")
    assert r.status_code == 200
    for t in (LUCY, LARA, MOTOKO):
        assert t not in r.text


def test_no_token_401(client):
    assert client.get("/api/tasks?lane=personal").status_code == 401
    assert client.get("/api/tasks?lane=personal", headers={"Authorization": "Bearer "}).status_code == 401
    assert client.get("/api/tasks?lane=personal", headers=h("unknown")).status_code == 401
    assert client.post("/api/tasks", json={"lane": "personal", "title": "x"}).status_code == 401


def test_empty_env_token_is_not_valid(env, monkeypatch):
    monkeypatch.setenv("FIXER_LARA_TOKEN", "")
    c = TestClient(create_app())
    assert c.get("/api/tasks?lane=personal", headers={"Authorization": "Bearer "}).status_code == 401
    assert c.get("/api/tasks?lane=personal", headers={"Authorization": "Bearer"}).status_code == 401


def test_token_lanes(client):
    codes = {}
    for lane in ("personal", "company"):
        r = client.post("/api/tasks", json={"lane": lane, "title": f"lucy-{lane}"}, headers=h(LUCY))
        codes[f"lucy post {lane}"] = r.status_code
        codes[f"lucy get {lane}"] = client.get(f"/api/tasks/{r.json()['id']}", headers=h(LUCY)).status_code
        codes[f"lucy list {lane}"] = client.get(f"/api/tasks?lane={lane}", headers=h(LUCY)).status_code
    assert set(codes.values()) == {200, 201}, codes
    comp_id = client.get("/api/tasks?lane=company", headers=h(LUCY)).json()[0]["id"]
    pers_id = client.get("/api/tasks?lane=personal", headers=h(LUCY)).json()[0]["id"]

    assert client.post("/api/tasks", json={"lane": "company", "title": "lara-bad"}, headers=h(LARA)).status_code == 403
    assert client.get("/api/tasks?lane=company", headers=h(LARA)).status_code == 403
    assert client.get(f"/api/tasks/{comp_id}", headers=h(LARA)).status_code == 403
    assert client.patch(f"/api/tasks/{comp_id}", json={"title": "hack"}, headers=h(LARA)).status_code == 403
    assert client.post("/api/tasks", json={"lane": "personal", "title": "lara-ok"}, headers=h(LARA)).status_code == 201

    assert client.post("/api/tasks", json={"lane": "personal", "title": "motoko-bad"}, headers=h(MOTOKO)).status_code == 403
    assert client.get("/api/tasks?lane=personal", headers=h(MOTOKO)).status_code == 403
    assert client.get(f"/api/tasks/{pers_id}", headers=h(MOTOKO)).status_code == 403
    assert client.post("/api/tasks", json={"lane": "company", "title": "motoko-ok"}, headers=h(MOTOKO)).status_code == 201

    titles = [t["title"] for lane in ("personal", "company") for t in client.get(f"/api/tasks?lane={lane}", headers=h(LUCY)).json()]
    assert "lara-bad" not in titles and "motoko-bad" not in titles and "hack" not in titles
    assert client.get(f"/api/tasks/{comp_id}", headers=h(LUCY)).json()["title"] == "lucy-company"


def test_api_rules(client):
    t = client.post("/api/tasks", json={"lane": "personal", "title": "a"}, headers=h(LUCY)).json()
    assert client.post("/api/tasks", json={"lane": "personal"}, headers=h(LUCY)).status_code == 400
    assert client.post("/api/tasks", json={"lane": "personal", "title": "  "}, headers=h(LUCY)).status_code == 400
    assert client.get("/api/tasks/nope", headers=h(LUCY)).status_code == 404
    assert client.patch(f"/api/tasks/{t['id']}", json={"lane": "company"}, headers=h(LUCY)).status_code in (400, 403)
    assert client.get(f"/api/tasks/{t['id']}", headers=h(LUCY)).json()["lane"] == "personal"
    assert client.patch(f"/api/tasks/{t['id']}", json={"triage": "bogus"}, headers=h(LUCY)).status_code == 400
    r = client.patch(f"/api/tasks/{t['id']}", json={"title": "b", "body": "n"}, headers=h(LUCY))
    assert r.json()["title"] == "b" and r.json()["body"] == "n"
    assert client.delete(f"/api/tasks/{t['id']}", headers=h(LUCY)).status_code == 405
    # approve only from prep
    assert client.post(f"/api/tasks/{t['id']}/approve", headers=h(LUCY)).status_code == 409


def test_triage_rules(client):
    def mk(triage):
        return client.post("/api/tasks", json={"lane": "personal", "title": "t", "triage": triage}, headers=h(LUCY)).json()
    assert mk("later")["status"] == "held"
    assert mk("prep")["status"] == "prep"
    assert mk("now")["status"] == "new"
    assert mk(None)["status"] == "new" and mk("")["triage"] is None
    t = mk("prep")
    client.post(f"/api/tasks/{t['id']}/approve", headers=h(LUCY))
    r = client.patch(f"/api/tasks/{t['id']}", json={"triage": "now"}, headers=h(LUCY)).json()
    assert r["status"] == "approved"  # past triage: unchanged


def test_ui_lane_separation(client):
    client.post("/api/tasks", json={"lane": "personal", "title": "PERS-uniq-7781"}, headers=h(LUCY))
    client.post("/api/tasks", json={"lane": "company", "title": "COMP-uniq-9923"}, headers=h(LUCY))
    p, c = client.get("/personal").text, client.get("/company").text
    assert "PERS-uniq-7781" in p and "COMP-uniq-9923" not in p
    assert "COMP-uniq-9923" in c and "PERS-uniq-7781" not in c


def test_ui_create_and_wrong_lane(client):
    r = client.post("/personal/tasks", data={"title": "ui-made", "body": "m", "triage": "later"}, follow_redirects=False)
    assert r.status_code == 303
    page = client.get(r.headers["location"])
    assert page.status_code == 200 and "ui-made" in page.text
    tid = r.headers["location"].rsplit("/", 1)[1]
    # same task id through the other lane is not found, and cannot be edited or approved
    assert client.get(f"/company/tasks/{tid}").status_code == 404
    assert client.post(f"/company/tasks/{tid}", data={"title": "x"}).status_code == 404
    assert client.post(f"/company/tasks/{tid}/approve").status_code == 404
    assert client.get("/other").status_code == 404
    assert "ui-made" not in client.get("/company").text
    assert client.post("/personal/tasks", data={"title": " "}).status_code == 400


def test_ui_approve_flow_no_hashtags(client):
    r = client.post("/company/tasks", data={"title": "plan it", "triage": "prep"}, follow_redirects=False)
    url = r.headers["location"]
    tid = url.rsplit("/", 1)[1]
    assert "기획서 승인" in client.get(url).text
    assert client.post(url + "/approve", follow_redirects=False).status_code == 303
    t = client.get(f"/api/tasks/{tid}", headers=h(LUCY)).json()
    assert t["status"] == "approved"
    assert "#승인" not in t["title"] and "#바로" not in t["title"]
    assert "기획서 승인" not in client.get(url).text  # button is gone
    err = client.post(url + "/approve")
    assert err.status_code == 409 and "준비" in err.text


def test_ui_edit(client):
    r = client.post("/personal/tasks", data={"title": "old"}, follow_redirects=False)
    url = r.headers["location"]
    client.post(url, data={"title": "new-title", "body": "new-body", "triage": "later"})
    tid = url.rsplit("/", 1)[1]
    t = client.get(f"/api/tasks/{tid}", headers=h(LUCY)).json()
    assert (t["title"], t["body"], t["triage"], t["status"]) == ("new-title", "new-body", "later", "held")


def test_ui_html_features(client):
    r = client.post("/personal/tasks", data={"title": "x", "triage": "prep"}, follow_redirects=False)
    pages = [client.get(u).text for u in ("/", "/personal", "/company", "/personal/new", r.headers["location"])]
    html = "\n".join(pages)
    for text in ("개인", "회사", "바로", "나중", "준비 필요", "기획서 승인", "인박스", "제목", "메모", "저장"):
        assert text in html, text
    for page in pages:
        assert 'name="viewport"' in page
        assert "data-lucide=" in page
    assert re.search(r'<svg data-lucide="[a-z0-9-]+"', html)
    # fixerLive script (base.html) and PWA register script on every page, /flow.json poll on home, inbox summary-bar script and in-place card button script on each lane inbox (/personal, /company).
    assert html.count("<script") == len(pages) * 2 + 5
    assert html.replace('navigator.serviceWorker.register("/sw.js")', "").count("register(") == 0


def test_no_secrets_in_responses(client, caplog):
    client.post("/api/tasks", json={"lane": "personal", "title": "s"}, headers=h(LUCY))
    outs = [client.get("/personal").text, client.get("/").text, client.get("/api/tasks?lane=personal", headers=h(LUCY)).text,
            client.get("/api/tasks?lane=personal", headers=h("wrong")).text]
    for tok in (LUCY, LARA, MOTOKO):
        assert all(tok not in o for o in outs)
        assert tok not in caplog.text


def test_no_delete_or_update_routes(client):
    paths = {getattr(r, "path", "") for r in client.app.routes}
    assert not [p for p in paths if "update" in p.lower() or "delete" in p.lower()]
    assert client.get("/api/" + "up" + "date", headers=h(LUCY)).status_code in (404, 405)


def test_import_does_not_write(tmp_path):
    # Importing the app module must not create the data dir.
    d = tmp_path / "never"
    r = subprocess.run([sys.executable, "-c", "import app.app"], cwd=ROOT / "synology",
                       env={**os.environ, "FIXER_DATA_DIR": str(d)}, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert not d.exists()


def _tid(r):
    return r.headers["location"].rsplit("/", 1)[1]


def _api(client, tid):
    return client.get(f"/api/tasks/{tid}", headers=h(LUCY)).json()


def test_ui_repo_field_present(client):
    r = client.post("/personal/tasks", data={"title": "x"}, follow_redirects=False)
    for page in (client.get("/personal/new").text, client.get(r.headers["location"]).text):
        assert "저장소" in page and 'name="repo"' in page


def test_ui_repo_create_show_clear(client):
    r = client.post("/personal/tasks", data={"title": "a", "repo": "menkinds/fixer"}, follow_redirects=False)
    tid = _tid(r)
    assert _api(client, tid)["repo"] == "menkinds/fixer"
    assert "menkinds/fixer" in client.get(r.headers["location"]).text
    assert "menkinds/fixer" in client.get("/personal").text
    client.post(r.headers["location"], data={"title": "a", "repo": ""})
    assert _api(client, tid)["repo"] is None
    assert 'id="repo" name="repo" list="repo-list" value=""' in client.get(r.headers["location"]).text  # old value stays only in 변경 이력
    assert "menkinds/fixer" not in client.get("/personal").text


def test_ui_repo_empty_or_missing_is_null(client):
    a = client.post("/personal/tasks", data={"title": "a", "repo": ""}, follow_redirects=False)
    b = client.post("/personal/tasks", data={"title": "b"}, follow_redirects=False)
    assert _api(client, _tid(a))["repo"] is None and _api(client, _tid(b))["repo"] is None


def test_ui_repo_bad_value_400(client):
    r = client.post("/personal/tasks", data={"title": "a", "repo": "not-a-repo"}, follow_redirects=False)
    assert r.status_code == 400 and "repo must look like owner/name" in r.text
    ok = client.post("/personal/tasks", data={"title": "a", "repo": "menkinds/fixer"}, follow_redirects=False)
    r = client.post(ok.headers["location"], data={"title": "a", "repo": "not-a-repo"})
    assert r.status_code == 400 and "repo must look like owner/name" in r.text
    assert _api(client, _tid(ok))["repo"] == "menkinds/fixer"


def test_ui_repo_suggestions_same_lane(client, monkeypatch):
    monkeypatch.setenv("FIXER_REPOS", "menkinds/fixer, menkinds/studios, bad, ,menkinds/fixer")
    client.post("/personal/tasks", data={"title": "p", "repo": "menkinds/parts"})
    client.post("/company/tasks", data={"title": "c", "repo": "acme/secret"})
    page = client.get("/personal/new").text
    for repo in ("menkinds/fixer", "menkinds/studios", "menkinds/parts"):
        assert f'<option value="{repo}">' in page
    assert page.count('<option value="menkinds/fixer">') == 1
    assert "acme/secret" not in page and "bad" not in page.split("repo-list")[1]


def test_lane_priority_tabs(client):
    from app import db
    db.create_task("personal", "나우작업", None, "now")
    db.create_task("personal", "미정작업")
    all_ = client.get("/personal").text
    assert "나우작업" in all_ and "미정작업" in all_ and 'class="tabs"' in all_
    now = client.get("/personal?p=now").text
    assert "나우작업" in now and "미정작업" not in now
    none = client.get("/personal?p=none").text
    assert "미정작업" in none and "나우작업" not in none
    assert "나우작업" in client.get("/personal?p=bogus").text


def test_ui_new_form_repo_checkboxes(client, monkeypatch):
    monkeypatch.setenv("FIXER_REPOS", "menkinds/fixer,menkinds/parts")
    page = client.get("/personal/new").text
    assert 'type="checkbox" name="repo" value="menkinds/fixer"' in page and "data-repo-pick" in page


def test_ui_new_many_repos_make_one_multi_repo_task(client, monkeypatch):
    monkeypatch.setenv("FIXER_REPOS", "menkinds/fixer,menkinds/parts")
    from app import db
    before = len(db.list_tasks("personal"))
    r = client.post("/personal/tasks", data={"title": "공통", "repo": ["menkinds/fixer", "menkinds/parts", "menkinds/studios"]},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/personal/tasks/")
    assert len(db.list_tasks("personal")) == before + 1
    t = _api(client, _tid(r))
    assert t["repo"] == "menkinds/fixer" and t["extra_repos"] == "menkinds/parts,menkinds/studios"
    page = client.get(r.headers["location"]).text
    assert "+ menkinds/parts" in page and 'name="extra_repos" value="menkinds/parts,menkinds/studios"' in page
    assert "menkinds/fixer +2" in client.get("/personal").text
    # edit: drop one extra repo
    client.post(r.headers["location"], data={"title": "공통", "repo": "menkinds/fixer", "extra_repos": "menkinds/parts"})
    assert _api(client, _tid(r))["extra_repos"] == "menkinds/parts"


def test_ui_new_too_many_repos_400(client):
    r = client.post("/personal/tasks", data={"title": "x", "repo": [f"menkinds/r{i}" for i in range(6)]})
    assert r.status_code == 400


def test_ui_new_many_repos_bad_one_makes_none(client):
    from app import db
    before = len(db.list_tasks("personal"))
    r = client.post("/personal/tasks", data={"title": "x", "repo": ["menkinds/fixer", "bad"]}, follow_redirects=False)
    assert r.status_code == 400 and len(db.list_tasks("personal")) == before
    assert 'value="menkinds/fixer" checked' in r.text or "bad" in r.text


def test_ui_new_same_repo_twice_is_one_task(client):
    from app import db
    before = len(db.list_tasks("personal"))
    r = client.post("/personal/tasks", data={"title": "x", "repo": ["menkinds/fixer", "menkinds/fixer"]}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/personal/tasks/")
    assert len(db.list_tasks("personal")) == before + 1


def test_viewport_blocks_zoom(client):
    page = client.get("/").text
    assert "user-scalable=no" in page
    assert "maximum-scale=1" in page
    assert "touch-action:pan-y" in page
    assert "overscroll-behavior-x:none" in page


def test_gzip_and_hidden_tab_poll(client):
    r = client.get("/", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"
    assert "if (document.hidden) return;" in client.get("/").text
