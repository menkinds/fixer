"""A Muse token named "miu": presence counts as muse, and its ask_lucy goes straight to Lucy (not back via Hermes)."""

import pytest

from app import db, muse_status, oauth
from tests.test_mcp_dispatch import LUCY, client, env, hook, mcp  # noqa: F401
from tests.test_oauth import get_token


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FIXER_OAUTH_ALLOWED_EMAILS", "owner@example.test")
    monkeypatch.setenv("FIXER_QUESTION_ROUTE", "hermes")
    monkeypatch.setenv("FIXER_HERMES_WEBHOOK_URL", "http://127.0.0.1:9/hermes")
    monkeypatch.setenv("FIXER_HERMES_WEBHOOK_SECRET", "s")
    oauth.REGISTER_LIMIT.reset()
    oauth.TOKEN_LIMIT.reset()


@pytest.fixture()
def MIU(client):
    return get_token(client, agent="miu", role="muse", lanes=("personal",))[0].json()["access_token"]


def seen(agent):
    conn = db.connect()
    try:
        r = conn.execute("SELECT seen_at FROM agent_seen WHERE agent = ?", (agent,)).fetchone()
    finally:
        conn.close()
    return r[0] if r else None


def test_miu_call_touches_muse(client, MIU):
    conn = db.connect()
    conn.execute("DELETE FROM agent_seen")
    conn.commit()
    conn.close()
    assert mcp(client, MIU, "list_tasks")[0] == 200
    assert seen("muse") is not None
    assert muse_status.view()["last_call"] is not None


def test_muse_ask_lucy_skips_hermes(client, MIU, monkeypatch):
    sent = []
    monkeypatch.setattr("app.question_route._post_hermes", lambda q, *a: sent.append(q["id"]) or True)
    code, q = mcp(client, MIU, "ask_lucy", title="CI 로그를 붙여 주십시오")
    assert code == 200
    assert q["route_to"] == "lucy" and q["status"] == "open"
    assert sent == []
    assert mcp(client, LUCY, "list_questions")[1][0]["id"] == q["id"]


def test_lucy_ask_lucy_still_goes_to_hermes(client, monkeypatch):
    sent = []
    monkeypatch.setattr("app.question_route._post_hermes", lambda q, *a: sent.append(q["id"]) or True)
    code, q = mcp(client, LUCY, "ask_lucy", title="from lucy token")
    assert code == 200 and sent == [q["id"]]
