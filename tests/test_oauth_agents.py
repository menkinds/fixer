"""OAuth agents: consent picks name, role and lanes; the token maps to the one role table; refresh, revoke, owner page."""

import json
import re
import sqlite3

import pytest

from app import agents, db, mcp as mcp_mod
from tests.test_oauth import (GROK, LARA, LUCY, OWNER, VERIFIER, authorize, call, client, decide, get_token, href,  # noqa: F401
                              register, rpc)

ALL = {t[0] for t in mcp_mod.TOOLS}
OTHER = {"Cf-Access-Authenticated-User-Email": "other@example.test"}


def connect(c, agent, role, lanes=("personal",), scope="write"):
    r, cid, _ = get_token(c, scope, agent=agent, role=role, lanes=lanes)
    assert r.status_code == 200, r.text
    return r.json()["access_token"], r.json()["refresh_token"], cid


def listed(c, tok):
    return {t["name"] for t in rpc(c, tok, "tools/list").json()["result"]["tools"]}


def text(res):
    return json.loads(res["content"][0]["text"])


def test_role_limits_apply_to_oauth_tokens(client):
    tok, _, _ = connect(client, "scout", "hermes")  # a new name with the hermes role
    assert listed(client, tok) == set(agents.HERMES_TOOLS)
    for name in ALL - set(agents.HERMES_TOOLS):
        res = call(client, tok, name, {"id": "x", "title": "x"})
        assert res["isError"] is True and text(res)["code"] == 403, name
        assert "hermes" in text(res)["error"] and tok not in text(res)["error"]
    assert call(client, tok, "list_tasks", {})["isError"] is False
    muse, _, _ = connect(client, "muse", "muse")
    assert listed(client, muse) == set(agents.MUSE_TOOLS)
    lucy, _, _ = connect(client, "lucy", "lucy", ("personal", "company"))
    assert listed(client, lucy) == ALL
    assert call(client, lucy, "report_usage", {"agent": "lucy", "percent_used": 3})["isError"] is False


def test_actor_comes_from_the_token(client):
    tok, _, _ = connect(client, "scout", "hermes")
    made = call(client, tok, "create_task", {"lane": "personal", "title": "by scout", "actor": "lucy"})
    assert made["isError"] is False
    ev = text(call(client, tok, "report_event", {"kind": "other", "result": "ok", "note": "n", "actor": "lucy"}))
    assert ev["actor"] == "scout"
    t = text(made)
    note = text(call(client, tok, "append_note", {"id": t["id"], "note": "hello"}))
    assert "scout" in note["body"]
    assert "scout" in client.get("/events").text
    muse, _, _ = connect(client, "muse", "muse")
    q = text(call(client, muse, "ask_lucy", {"title": "why", "agent": "lucy"}))
    assert q["agent"] == "muse"


def test_lanes_chosen_on_the_consent_screen(client):
    p, _, _ = connect(client, "muse", "muse", ("personal",))
    assert call(client, p, "create_task", {"lane": "personal", "title": "a"})["isError"] is False
    bad = call(client, p, "create_task", {"lane": "company", "title": "b"})
    assert bad["isError"] is True and text(bad)["code"] == 403
    c, _, _ = connect(client, "scout2", "muse", ("company",))
    assert call(client, c, "create_task", {"lane": "company", "title": "c"})["isError"] is False
    assert {t["lane"] for t in text(call(client, c, "list_tasks", {}))} <= {"company"}
    page = authorize(client, register(client).json()["client_id"])
    assert 'value="company">' in page.text and "checked" in page.text.split('value="personal"')[1][:20]
    assert 'value="company" checked' not in page.text


@pytest.mark.parametrize("fields,ok", [
    ({"agent": "Bad Name!", "role": "hermes"}, False),
    ({"agent": "x", "role": "hermes"}, False),
    ({"agent": "scout", "role": "nobody"}, False),
    ({"agent": "lucy", "role": "hermes"}, False),   # an existing name keeps its own role
    ({"agent": "hermes", "role": "lucy"}, False),
    ({"agent": "owner", "role": "hermes"}, False),  # reserved
    ({"agent": "scout", "role": "hermes", "lanes": ()}, False),
    ({"agent": "scout", "role": "hermes", "lanes": ("mars",)}, False),
    ({"agent": "scout", "role": "lucy"}, True),
    ({"agent": "hermes", "role": "hermes"}, True),
])
def test_consent_validation(client, fields, ok):
    cid = register(client).json()["client_id"]
    page = authorize(client, cid)
    res = decide(client, page, **{"lanes": ("personal",), **fields})
    assert (res.status_code == 200) is ok
    if not ok:
        assert res.status_code == 400
        # the request stays usable, so the owner can fix the choice
        assert decide(client, page, agent="scout", role="hermes").status_code == 200


def test_refresh_rotates_and_keeps_the_agent(client):
    access, refresh, cid = connect(client, "scout", "hermes")
    r = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": refresh, "client_id": cid})
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["access_token"] != access and new["refresh_token"] != refresh
    assert rpc(client, access, "ping").status_code == 401  # the old access token is gone
    assert listed(client, new["access_token"]) == set(agents.HERMES_TOOLS)
    old = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": refresh, "client_id": cid})
    assert old.status_code == 400 and old.json()["error"] == "invalid_grant"
    wrong = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": new["refresh_token"],
                                              "client_id": "fxc_other"})
    assert wrong.status_code == 400
    # one row only: the owner page does not grow on refresh
    assert len(client.get("/agents", headers=OWNER).text.split("data-agent=")) == 2


def test_expired_refresh_and_access(client):
    access, refresh, cid = connect(client, "scout", "hermes")
    conn = sqlite3.connect(db.db_path())
    conn.execute("UPDATE oauth_tokens SET expires_at = '2020-01-01T00:00:00+00:00'")
    conn.commit()
    assert rpc(client, access, "ping").status_code == 401
    assert client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": refresh,
                                             "client_id": cid}).status_code == 200
    conn.execute("UPDATE oauth_tokens SET refresh_expires_at = '2020-01-01T00:00:00+00:00'")
    conn.commit()
    assert client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": refresh,
                                             "client_id": cid}).status_code == 400


def test_revoke_stops_access_and_refresh(client):
    access, refresh, cid = connect(client, "scout", "hermes")
    assert rpc(client, access, "ping").status_code == 200
    # RFC 7009 endpoint: the client revokes its own token; always 200
    assert client.post("/oauth/revoke", data={"token": "fxo_nothing"}).status_code == 200
    assert client.post("/oauth/revoke", data={"token": refresh}).status_code == 200
    assert rpc(client, access, "ping").status_code == 401
    assert client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": refresh,
                                             "client_id": cid}).status_code == 400


def test_owner_page_lists_and_revokes(client, monkeypatch):
    assert client.get("/agents").status_code == 403
    assert client.get("/agents", headers=OTHER).status_code == 403
    assert "data-empty" in client.get("/agents", headers=OWNER).text
    tok, refresh, _ = connect(client, "scout", "hermes", ("personal", "company"))
    muse, _, _ = connect(client, "muse", "muse")
    call(client, tok, "list_tasks", {})
    page = client.get("/agents", headers=OWNER).text
    for needle in ("scout", "hermes", "muse", "personal", "company", 'data-lucide="x"', 'data-lucide="plug"', "/revoke"):
        assert needle in page
    assert tok not in page and refresh not in page and "fxo_" not in page and "fxr_" not in page
    assert "아직 없음" in page  # muse was never used
    rid = re.search(r'data-agent="scout".*?action="/agents/(\d+)/revoke"', page, re.S).group(1)
    assert client.post(f"/agents/{rid}/revoke", headers=OTHER, follow_redirects=False).status_code == 403
    assert rpc(client, tok, "ping").status_code == 200
    bad = client.post(f"/agents/{rid}/revoke", headers={**OWNER, "Origin": "https://evil.example"}, follow_redirects=False)
    assert bad.status_code == 403 and rpc(client, tok, "ping").status_code == 200
    r = client.post(f"/agents/{rid}/revoke", headers=OWNER, follow_redirects=False)
    assert r.status_code == 303
    assert rpc(client, tok, "ping").status_code == 401
    assert rpc(client, muse, "ping").status_code == 200
    page = client.get("/agents", headers=OWNER).text
    assert "scout" not in page and "muse" in page


def test_owner_page_pages_of_100(client):
    now = "2099-01-01T00:00:00+00:00"
    conn = sqlite3.connect(db.db_path())
    for i in range(205):
        conn.execute("INSERT INTO oauth_tokens (token_hash, client_id, client_name, scope, created_at, expires_at,"
                     " agent, role, lanes) VALUES (?, 'c', 'app', 'write', ?, ?, ?, 'hermes', 'personal')",
                     (f"h{i}", now, now, f"bot{i:03d}"))
    conn.commit()
    def names(q):
        return re.findall(r'data-agent="(bot\d+)"', client.get("/agents" + q, headers=OWNER).text)
    p1, p2, p3 = names(""), names("?page=2"), names("?page=3")
    assert (len(p1), len(p2), len(p3)) == (100, 100, 5)
    assert not set(p1) & set(p2) and p1[0] == "bot204"
    assert names("?page=99") == p3 and names("?page=abc") == p1
    assert 'rel="next"' in client.get("/agents", headers=OWNER).text


def test_old_oauth_token_keeps_old_rights(client):
    """A token made before agents existed has no role: it behaves as Lucy with both lanes."""
    tok, _, _ = connect(client, "lucy", "lucy", ("personal", "company"))
    conn = sqlite3.connect(db.db_path())
    conn.execute("UPDATE oauth_tokens SET agent = NULL, role = NULL, lanes = NULL")
    conn.commit()
    assert listed(client, tok) == ALL
    assert call(client, tok, "create_task", {"lane": "company", "title": "x"})["isError"] is False
    assert "lucy" in client.get("/agents", headers=OWNER).text


def test_legacy_tokens_still_work(client, monkeypatch):
    monkeypatch.setenv("FIXER_HERMES_TOKEN", "fake-hermes-H1")
    assert listed(client, "fake-hermes-H1") == set(agents.HERMES_TOOLS)
    assert listed(client, LUCY) == ALL
    assert rpc(client, LARA, "tools/list").status_code == 200
    ev = text(call(client, "fake-hermes-H1", "report_event", {"kind": "other", "result": "ok", "note": "x"}))
    assert ev["actor"] == "hermes"
    assert client.get("/api/tasks?lane=personal", headers={"Authorization": f"Bearer {LUCY}"}).status_code == 200
    assert client.get("/api/tasks?lane=personal", headers={"Authorization": "Bearer fake-hermes-H1"}).status_code == 403
    assert "hermes" in client.get("/agents", headers=OWNER).text  # legacy agents are listed by name only


def test_no_token_values_leak(client, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    access, refresh, _ = connect(client, "scout", "hermes")
    call(client, access, "list_tasks", {})
    client.post("/oauth/revoke", data={"token": refresh})
    for rec in caplog.records:
        assert access not in rec.getMessage() and refresh not in rec.getMessage()
    dump = " ".join(str(v) for row in sqlite3.connect(db.db_path()).execute("SELECT * FROM oauth_tokens") for v in row)
    assert access not in dump and refresh not in dump
    meta = client.get("/.well-known/oauth-authorization-server").json()
    assert meta["revocation_endpoint"].endswith("/oauth/revoke") and "refresh_token" in meta["grant_types_supported"]


def _issue(c, **form):
    data = {"agent": "miu", "role": "hermes", "lane": ["personal"], "scope": "read", "days": "90", **form}
    return c.post("/agents/issue", headers=OWNER, data=data)


def test_admin_tab_issues_a_key_that_works_on_mcp_once_shown(client):
    page = client.get("/agents", headers=OWNER).text
    assert 'href="/agents"' in page and 'aria-label="관리자"' in page and 'action="/agents/issue"' in page
    r = _issue(client)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    key = re.search(r'id="new-key" readonly value="(fxo_[^"]+)"', r.text).group(1)
    assert key not in client.get("/agents", headers=OWNER).text  # shown once
    assert listed(client, key) == set(agents.HERMES_TOOLS)  # the role's list; read scope is checked per call
    assert call(client, key, "list_tasks", {})["isError"] is False
    res = call(client, key, "create_task", {"lane": "personal", "title": "x"})
    assert res["isError"] is True and text(res)["code"] == 403
    # plain API key fields: the key without "Bearer", or in X-Api-Key
    for h in ({"Authorization": key}, {"X-Api-Key": key}):
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        assert client.post("/mcp", json=body, headers=h).status_code == 200
    assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                       headers={"X-Api-Key": "fxo_wrong"}).status_code == 401
    page = client.get("/agents", headers=OWNER).text
    assert 'data-agent="miu"' in page and "관리자 발급 키" in page and "만료" in page
    rid = re.search(r'data-agent="miu".*?action="/agents/(\d+)/revoke"', page, re.S).group(1)
    client.post(f"/agents/{rid}/revoke", headers=OWNER, follow_redirects=False)
    assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                       headers={"X-Api-Key": key}).status_code == 401


def test_issue_key_owner_only_and_checked(client):
    assert client.post("/agents/issue", headers=OTHER, data={"agent": "miu"}).status_code == 403
    assert _issue(client, agent="lucy", role="hermes").status_code == 400  # a known name keeps its own role
    assert _issue(client, days="7").status_code == 400
    assert _issue(client, lane=[]).status_code == 400
    bad = client.post("/agents/issue", headers={**OWNER, "Origin": "https://evil.example"},
                      data={"agent": "miu", "role": "hermes", "lane": "personal", "scope": "read", "days": "90"})
    assert bad.status_code == 403
    r = _issue(client, scope="write", days="0")
    assert r.status_code == 200 and "만료 없음" in r.text
