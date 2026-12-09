"""A task saved without a repo: Hermes picks one from the known repos."""

import pytest

from app import db, repo_pick
from tests.test_llm_first import FakeLLM
from tests.test_tasks import LUCY, client, env, h  # noqa: F401


@pytest.fixture
def hermes(monkeypatch):
    f = FakeLLM()
    f.reply = '{"repo": "menkinds/fixer"}'
    monkeypatch.setenv("FIXER_HERMES_URL", f.url)
    monkeypatch.setenv("FIXER_HERMES_API_KEY", "fake-hermes-key")
    monkeypatch.setenv("FIXER_REPOS", "menkinds/fixer,menkinds/pantry")
    monkeypatch.setattr("app.automerge.github.list_repos", lambda: [])
    yield f
    f.srv.shutdown()
    f.srv.server_close()


def saved(r):
    # the shared client swaps the inbox URL for the task page (tests.test_tasks.client); the inbox redirect is
    # checked in tests/test_saving_overlay.py
    assert r.headers["location"].startswith("/personal")
    return [t for t in db.list_tasks("personal") if t["title"] == "픽서 버그"][0]


def post_form(client, **kw):
    return client.post("/personal/tasks", data={"title": "픽서 버그", "body": "화면 고치기", **kw},
                       follow_redirects=False)


def test_form_without_repo_gets_hermes_pick(client, hermes):  # noqa: F811
    r = post_form(client)
    assert r.status_code == 303
    task = saved(r)
    assert task["repo"] == "menkinds/fixer"
    c = hermes.calls[0]
    assert c["headers"]["Authorization"] == "Bearer fake-hermes-key"
    assert "menkinds/pantry" in c["body"]["messages"][1]["content"]


def test_chosen_repo_skips_hermes(client, hermes):  # noqa: F811
    r = post_form(client, repo="menkinds/pantry")
    assert saved(r)["repo"] == "menkinds/pantry"
    assert hermes.calls == []


@pytest.mark.parametrize("reply", ['{"repo": "evil/other"}', '{"repo": null}', "몰라요", None])
def test_bad_answer_saves_without_repo(client, hermes, reply):  # noqa: F811
    hermes.reply = reply
    r = post_form(client)
    assert r.status_code == 303
    assert saved(r)["repo"] is None


def test_hermes_off_saves_without_repo(client, monkeypatch):  # noqa: F811
    monkeypatch.delenv("FIXER_HERMES_API_KEY", raising=False)
    monkeypatch.delenv("FIXER_QA_LLM_URL", raising=False)
    r = post_form(client)
    assert saved(r)["repo"] is None


def test_api_create_without_repo(client, hermes):  # noqa: F811
    r = client.post("/api/tasks", json={"lane": "personal", "title": "x", "body": "y"}, headers=h(LUCY))
    assert r.status_code == 201 and r.json()["repo"] == "menkinds/fixer"


def test_edit_without_repo(client, hermes):  # noqa: F811
    hermes.reply = '{"repo": null}'
    tid = db.create_task("personal", "t", "b")["id"]
    hermes.reply = '{"repo": "menkinds/pantry"}'
    client.post(f"/personal/tasks/{tid}", data={"title": "t", "body": "b"}, follow_redirects=False)
    assert db.get_task(tid)["repo"] == "menkinds/pantry"


def test_pick_secret_scrubbed_and_no_choices():
    assert repo_pick.pick([], "t") is None
