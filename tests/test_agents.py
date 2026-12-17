"""Agent table: identity from the token, allowed tools per role, actor from the token."""

import json

import pytest

from app import agents
from app import mcp as mcp_mod
from app import oauth
from tests.test_mcp_dispatch import LARA, LUCY, MOTOKO, client, env, hook, mcp  # noqa: F401
from tests.test_oauth import authorize, decide, get_token

HERMES = "fake-hermes-H1"  # legacy fixed token, still works
ALL = {t[0] for t in mcp_mod.TOOLS}


@pytest.fixture(autouse=True)
def tokens(monkeypatch):
    monkeypatch.setenv("FIXER_HERMES_TOKEN", HERMES)
    monkeypatch.setenv("FIXER_OAUTH_ALLOWED_EMAILS", "owner@example.test")
    oauth.REGISTER_LIMIT.reset()
    oauth.TOKEN_LIMIT.reset()


@pytest.fixture()
def MUSE(client):
    """Muse has no env token any more: the owner approves it on the consent screen."""
    return get_token(client, agent="muse", role="muse", lanes=("personal",))[0].json()["access_token"]


def listed(client, token):
    r = client.post("/mcp", headers={"Authorization": f"Bearer {token}"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    return {t["name"] for t in r.json()["result"]["tools"]}


def task(client):
    return mcp(client, LUCY, "create_task", lane="personal", title="t", body="old body")[1]



def test_table_lists(client):
    assert {a.name for a in agents.AGENTS} >= {"lucy", "muse", "hermes"}
    assert agents.BY_NAME["lucy"].tools is None
    assert set(agents.HERMES_TOOLS) <= set(agents.MUSE_TOOLS) | {"escalate_to_muse"}
    assert "escalate_to_lucy" in agents.MUSE_TOOLS and "escalate_to_muse" not in agents.MUSE_TOOLS
    for t in ("answer_question", "create_task", "close_task", "ask_lucy", "update_task"):
        assert t in agents.MUSE_TOOLS and t not in ("close_task", "ask_lucy", "update_task") or t in agents.MUSE_TOOLS
    for t in ("close_task", "ask_lucy", "update_task"):
        assert t not in agents.HERMES_TOOLS
    assert ALL >= set(agents.MUSE_TOOLS) and ALL >= set(agents.HERMES_TOOLS)


def test_tool_lists(client, MUSE):
    assert listed(client, HERMES) == set(agents.HERMES_TOOLS)
    assert listed(client, MUSE) == set(agents.MUSE_TOOLS)
    assert listed(client, LUCY) == ALL


@pytest.mark.parametrize("who", ["hermes", "muse"])
def test_denied_tools_403_with_names(client, request, who):
    token, role = (HERMES, "hermes") if who == "hermes" else (request.getfixturevalue("MUSE"), "muse")
    t = task(client)
    for name in ALL - set(agents.BY_NAME[role].tools):
        code, out = mcp(client, token, name, id=t["id"], title="x")
        assert code == 403, name
        assert role in out["error"] and name in out["error"]
        assert token not in out["error"]


def test_hermes_allowed(client):
    t = task(client)
    assert mcp(client, HERMES, "list_tasks")[0] == 200
    assert mcp(client, HERMES, "get_task", id=t["id"])[0] == 200
    assert mcp(client, HERMES, "list_questions")[0] == 200
    assert mcp(client, HERMES, "get_task_history", id=t["id"])[0] == 200
    code, out = mcp(client, HERMES, "append_note", id=t["id"], note="from hermes")
    assert code == 200 and "from hermes" in out["body"] and "hermes" in out["body"]
    code, ev = mcp(client, HERMES, "report_event", kind="other", result="ok", note="x")
    assert code == 200 and ev["actor"] == "hermes"


def test_muse_allowed_and_actor(client, MUSE):
    t = task(client)
    code, ev = mcp(client, MUSE, "report_event", kind="other", result="ok", note="x", actor="lucy")
    assert code == 200 and ev["actor"] == "muse"
    code, out = mcp(client, MUSE, "append_note", id=t["id"], note="muse note")
    assert code == 200 and "muse" in out["body"]
    code, new = mcp(client, MUSE, "create_task", lane="personal", title="by muse")
    assert code == 200
    page = client.get("/events").text
    assert "muse" in page
    assert mcp(client, MUSE, "update_task", id=t["id"], title="new title")[0] == 200
    assert mcp(client, MUSE, "update_task", id=t["id"], body="old body changed")[0] == 403
    assert mcp(client, MUSE, "update_task", id=t["id"], body="x", replace_body_confirm=True)[0] == 403
    assert mcp(client, LUCY, "get_task", id=t["id"])[1]["body"].startswith("old body")
    code, q = mcp(client, MUSE, "ask_lucy", title="why", agent="lucy")
    assert code == 200 and q["agent"] == "muse"
    assert mcp(client, MUSE, "answer_question", id=q["id"], action="close", answer="ok")[0] == 200
    assert mcp(client, MUSE, "close_task", id=t["id"], status="closed")[0] == 200
    assert mcp(client, MUSE, "ask_owner", title="x")[0] == 403
    assert mcp(client, MUSE, "report_usage", percent_used=5)[0] == 200  # own usage only
    assert mcp(client, MUSE, "report_usage", agent="lucy", percent_used=5)[0] == 403
    assert mcp(client, MUSE, "claim_event", event_id="nope")[0] == 404


def test_muse_cannot_use_api(client, MUSE):
    r = client.get("/api/tasks?lane=personal", headers={"Authorization": f"Bearer {MUSE}"})
    assert r.status_code == 401  # OAuth tokens are valid on /mcp only


def test_muse_has_no_env_token(client, monkeypatch):
    assert agents.BY_NAME["muse"].token_env is None
    monkeypatch.setenv("FIXER_MUSE_TOKEN", "fake-muse-M1")  # the old key is ignored
    r = client.post("/mcp", headers={"Authorization": "Bearer fake-muse-M1"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401
    r = client.post("/mcp", headers={"Authorization": "Bearer "},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401


def test_lucy_keeps_everything(client):
    t = task(client)
    assert mcp(client, LUCY, "update_task", id=t["id"], title="n")[0] == 200
    assert mcp(client, LUCY, "report_usage", agent="lucy", percent_used=3)[0] == 200
    code, ev = mcp(client, LUCY, "report_event", kind="pr_merged", result="ok")
    assert code == 200 and ev["actor"] == "lucy"
    assert mcp(client, LUCY, "ask_owner", title="q")[0] == 200
    code, out = mcp(client, LUCY, "append_note", id=t["id"], note="n")
    assert code == 200 and "lucy" in out["body"]
    code, q = mcp(client, LUCY, "ask_lucy", title="a", agent="someone")
    assert q["agent"] == "someone"  # unchanged behavior for Lucy


def test_lara_unchanged(client):
    assert mcp(client, LARA, "list_tasks")[0] == 200
    assert mcp(client, MOTOKO, "list_tasks")[0] == 200
    assert mcp(client, LARA, "claim_event", event_id="x")[0] == 403
