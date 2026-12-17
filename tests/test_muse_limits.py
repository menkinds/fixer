"""Muse (Miu) permission limits, actor name miu, and the shared ops-rules document."""

import pytest

from app import db, mcp as mcp_mod, oauth
from tests.test_mcp_dispatch import LUCY, client, env, hook, mcp  # noqa: F401
from tests.test_oauth import get_token


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FIXER_OAUTH_ALLOWED_EMAILS", "owner@example.test")
    oauth.REGISTER_LIMIT.reset()
    oauth.TOKEN_LIMIT.reset()


def tok(client, agent, role, lanes=("personal",)):
    return get_token(client, agent=agent, role=role, lanes=lanes)[0].json()["access_token"]


@pytest.fixture()
def MIU(client):
    return tok(client, "miu", "muse")


@pytest.fixture()
def MUSE_NAMED(client):
    return tok(client, "muse", "muse")


def test_create_task_limits(client, MIU):
    assert mcp(client, MIU, "create_task", lane="personal", title="x", owner_only=True)[0] == 403
    assert mcp(client, MIU, "create_task", lane="personal", title="x", priority="top")[0] == 403
    for triage in ("now", "later", "prep"):
        code, t = mcp(client, MIU, "create_task", lane="personal", title="f " + triage, triage=triage)
        assert code == 200
    assert "miu" in client.get("/events?actor=miu").text


def test_update_task_priority_top(client, MIU):
    _, t = mcp(client, LUCY, "create_task", lane="personal", title="t")
    assert mcp(client, MIU, "update_task", id=t["id"], priority="top")[0] == 403
    assert mcp(client, MIU, "update_task", id=t["id"], priority="low")[0] == 200


def test_report_event_kinds(client, MIU):
    code, ev = mcp(client, MIU, "report_event", kind="pr_merged", result="ok")
    assert code == 200 and ev["actor"] == "miu"
    for k in ("pr_closed", "deploy", "ci", "task_closed", "question_answered", "plan_approved", "routine_failed", "other"):
        assert mcp(client, MIU, "report_event", kind=k, result="ok")[0] == 200
    for k in ("cloudflare", "priority_work", "gbrain", "repo", "save", "runner"):
        assert mcp(client, MIU, "report_event", kind=k, result="ok")[0] == 403


def test_owner_tools_forbidden(client, MIU):
    assert mcp(client, MIU, "ask_owner", title="x")[0] == 403
    assert mcp(client, MIU, "withdraw_owner_question", id="x")[0] == 403


def test_token_named_muse_records_miu(client, MUSE_NAMED):
    _, t = mcp(client, LUCY, "create_task", lane="personal", title="t")
    code, out = mcp(client, MUSE_NAMED, "append_note", id=t["id"], note="hello")
    assert code == 200 and "[miu " in out["body"] and "[muse " not in out["body"]
    code, ev = mcp(client, MUSE_NAMED, "report_event", kind="other", result="ok")
    assert ev["actor"] == "miu"
    page = client.get("/events").text
    assert "miu" in page


def test_ops_rules_default_and_permissions(client, MIU):
    code, d = mcp(client, MIU, "get_ops_rules")
    assert code == 200 and "Lara shutdown: off" in d["text"] and "Rules owner: Lucy" in d["text"]
    assert d["updated_at"] is None
    assert mcp(client, LUCY, "get_ops_rules")[0] == 200
    assert mcp(client, MIU, "set_ops_rules", text="x")[0] == 403
    assert mcp(client, LUCY, "set_ops_rules", text="x" * 20001)[0] == 400


def test_ops_rules_set_by_lucy(client, MIU):
    code, d = mcp(client, LUCY, "set_ops_rules", text="새 규칙")
    assert code == 200 and d["text"] == "새 규칙" and d["updated_by"] == "lucy" and d["updated_at"]
    code, d = mcp(client, MIU, "get_ops_rules")
    assert d["text"] == "새 규칙"
    assert "운영 규칙 갱신" in client.get("/events?actor=lucy").text
    assert "운영 규칙" in client.get("/hermes").text


def test_ops_rules_other_roles_403(client):
    for role in ("lara",):
        t = tok(client, "lara1", role)
        assert mcp(client, t, "get_ops_rules")[0] == 403
    t = tok(client, "motoko1", "motoko", lanes=("company",))
    assert mcp(client, t, "get_ops_rules")[0] == 403
    t = tok(client, "eyes1", "eyes")
    assert mcp(client, t, "get_ops_rules")[0] == 403
