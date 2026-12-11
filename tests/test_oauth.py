import base64
import hashlib
import re
import sqlite3
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app import mcp, oauth
from app.db import db_path
from app.app import create_app

LUCY, LARA = "fake-lucy-AAA111", "fake-lara-BBB222"
GROK = "https://grok.com/connectors-oauth-exchange-code/"
OWNER = {"Cf-Access-Authenticated-User-Email": "owner@example.test"}
VERIFIER = "v" * 50
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("FIXER_LUCY_TOKEN", LUCY)
    monkeypatch.setenv("FIXER_LARA_TOKEN", LARA)
    for k in ("FIXER_MOTOKO_TOKEN", "FIXER_HERMES_TOKEN", "FIXER_PUBLIC_BASE_URL", "FIXER_OAUTH_REDIRECT_HOSTS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("FIXER_OAUTH_ALLOWED_EMAILS", "owner@example.test")
    oauth.REGISTER_LIMIT.reset()
    oauth.TOKEN_LIMIT.reset()
    with TestClient(create_app(), base_url="http://fixer.example.test", headers={"X-Forwarded-Proto": "https"}) as c:
        yield c


def register(c, uri=GROK, name="probe-lucy"):
    return c.post("/oauth/register", json={"client_name": name, "redirect_uris": [uri]})


def authorize(c, cid, uri=GROK, state="st123"):
    q = {"response_type": "code", "client_id": cid, "redirect_uri": uri, "code_challenge": CHALLENGE,
         "code_challenge_method": "S256", "state": state}
    return c.get("/oauth/authorize", params=q, headers=OWNER)


def decide(c, page, decision="allow", scope="write", agent="lucy", role="lucy", lanes=("personal", "company"),
           headers=OWNER):
    rid = re.search(r'name="request_id" value="([^"]+)"', page.text).group(1)
    return c.post("/oauth/authorize", data={"request_id": rid, "decision": decision, "scope": scope, "agent": agent,
                                            "role": role, "lane": list(lanes)}, headers=headers)


def href(resp):
    m = re.search(r'<a class="btn primary" href="([^"]+)">계속</a>', resp.text)
    assert m, resp.text
    return m.group(1).replace("&amp;", "&")


def get_token(c, scope="write", uri=GROK, **grant):
    cid = register(c, uri).json()["client_id"]
    res = decide(c, authorize(c, cid, uri), "allow", scope, **grant)
    code = parse_qs(urlsplit(href(res)).query)["code"][0]
    return c.post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "code_verifier": VERIFIER,
                                        "client_id": cid, "redirect_uri": uri}), cid, code


def rpc(c, token, method, params=None):
    return c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                  headers={"Authorization": f"Bearer {token}"})


def call(c, token, name, args):
    r = rpc(c, token, "tools/call", {"name": name, "arguments": args})
    assert r.status_code == 200
    return r.json()["result"]


def test_register_grok_ok_and_bad_hosts(client):
    r = register(client)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["token_endpoint_auth_method"] == "none" and body["client_id"] and r.headers["cache-control"] == "no-store"
    bad = register(client, "https://evil.example/cb")
    assert bad.status_code == 400 and bad.json()["error"] == "invalid_redirect_uri"
    assert register(client, "http://localhost:8787/callback").status_code == 201
    assert register(client, "http://evil.example/cb").status_code == 400
    assert register(client, GROK + "#frag").status_code == 400
    assert register(client, "https://GROK.com/x").status_code == 201


def test_extra_hosts_add_never_remove(client, monkeypatch):
    monkeypatch.setenv("FIXER_OAUTH_REDIRECT_HOSTS", "Extra.example")
    assert register(client, "https://extra.example/cb").status_code == 201
    assert register(client).status_code == 201


def test_register_rate_limit(client):
    codes = [register(client).status_code for _ in range(21)]
    assert codes[:20] == [201] * 20 and codes[20] == 429


@pytest.mark.parametrize("suffix", ["", "/mcp"])
def test_well_known(client, suffix):
    a = client.get("/.well-known/oauth-authorization-server" + suffix)
    assert a.status_code == 200
    j = a.json()
    assert j["registration_endpoint"] == "https://fixer.example.test/oauth/register"
    assert j["code_challenge_methods_supported"] == ["S256"]
    p = client.get("/.well-known/oauth-protected-resource" + suffix)
    assert p.status_code == 200
    assert p.json()["resource"] == "https://fixer.example.test/mcp"
    assert p.json()["authorization_servers"] == ["https://fixer.example.test"]


def test_public_base_url_override(client, monkeypatch):
    monkeypatch.setenv("FIXER_PUBLIC_BASE_URL", "https://pub.example.test/")
    assert client.get("/.well-known/oauth-protected-resource").json()["resource"] == "https://pub.example.test/mcp"


def test_authorize_needs_access_header(client):
    cid = register(client).json()["client_id"]
    q = {"response_type": "code", "client_id": cid, "redirect_uri": GROK, "code_challenge": CHALLENGE,
         "code_challenge_method": "S256"}
    assert client.get("/oauth/authorize", params=q).status_code == 403
    r = authorize(client, cid)
    assert r.status_code == 200
    for needle in ('<main class="gate">', "FIXER", "연결 허용", "거절", "<select", 'value="write"', 'value="read"', 'data-lucide="plug"',
                   'name="agent"', 'name="role"', 'value="muse"', 'value="personal" checked', 'value="company">'):
        assert needle in r.text
    assert r.headers["content-security-policy"].startswith("default-src 'none'")
    assert r.headers["cache-control"] == "no-store"
    bad = client.get("/oauth/authorize", params={**q, "code_challenge_method": "plain"}, headers=OWNER)
    assert bad.status_code == 400


def test_only_owner_can_approve(client, monkeypatch):
    cid = register(client).json()["client_id"]
    page = authorize(client, cid)
    assert page.status_code == 200
    other = {"Cf-Access-Authenticated-User-Email": "other@example.test"}
    q = {"response_type": "code", "client_id": cid, "redirect_uri": GROK, "code_challenge": CHALLENGE,
         "code_challenge_method": "S256"}
    assert client.get("/oauth/authorize", params=q, headers=other).status_code == 403
    # a non-owner cannot post a decision either, even with a valid request id
    assert decide(client, page, headers=other).status_code == 403
    assert decide(client, page, headers={}).status_code == 403
    assert sqlite3.connect(db_path()).execute("SELECT COUNT(*) FROM oauth_codes").fetchone()[0] == 0
    # the owner still can with the same request
    assert decide(client, page).status_code == 200
    # no owner configured: nobody approves
    monkeypatch.delenv("FIXER_OAUTH_ALLOWED_EMAILS")
    assert authorize(client, cid).status_code == 403
    # a form posted from another site is refused
    monkeypatch.setenv("FIXER_OAUTH_ALLOWED_EMAILS", "owner@example.test")
    page = authorize(client, cid)
    rid = re.search(r'name="request_id" value="([^"]+)"', page.text).group(1)
    r = client.post("/oauth/authorize", data={"request_id": rid, "decision": "allow", "scope": "write", "agent": "x1",
                                              "role": "hermes", "lane": ["personal"]},
                    headers={**OWNER, "Origin": "https://evil.example"})
    assert r.status_code == 403


def test_full_flow(client):
    cid = register(client).json()["client_id"]
    page = authorize(client, cid)
    res = decide(client, page)
    assert res.status_code == 200 and res.headers["content-security-policy"].startswith("default-src 'none'")
    assert "<script" not in res.text and "http-equiv" not in res.text
    url = href(res)
    assert url.startswith(GROK + "?")
    q = parse_qs(urlsplit(url).query)
    assert q["state"] == ["st123"] and q["code"]
    tok = client.post("/oauth/token", data={"grant_type": "authorization_code", "code": q["code"][0],
                                            "code_verifier": VERIFIER, "client_id": cid, "redirect_uri": GROK})
    assert tok.status_code == 200, tok.text
    t = tok.json()
    assert t["refresh_token"].startswith("fxr_")
    assert t["access_token"].startswith("fxo_") and t["token_type"] == "Bearer" and t["scope"] == "write"
    r = rpc(client, t["access_token"], "tools/list")
    assert r.status_code == 200 and len(r.json()["result"]["tools"]) == len(mcp.TOOLS)


def test_href_ampersand_when_uri_has_query(client):
    uri = "http://localhost:9/cb?x=1"
    cid = register(client, uri).json()["client_id"]
    res = decide(client, authorize(client, cid, uri))
    assert href(res).startswith(uri + "&code=")


def test_code_single_use_and_mismatch(client):
    tok, cid, code = get_token(client)
    assert tok.status_code == 200
    form = {"grant_type": "authorization_code", "code": code, "code_verifier": VERIFIER, "client_id": cid, "redirect_uri": GROK}
    again = client.post("/oauth/token", data=form)
    assert again.status_code == 400 and again.json()["error"] == "invalid_grant"
    for bad in ({"code_verifier": "w" * 50}, {"redirect_uri": "https://grok.com/other"}):
        cid2 = register(client).json()["client_id"]
        c2 = parse_qs(urlsplit(href(decide(client, authorize(client, cid2)))).query)["code"][0]
        r = client.post("/oauth/token", data={**form, "code": c2, "client_id": cid2, **bad})
        assert r.status_code == 400 and r.json()["error"] == "invalid_grant"


def test_token_rate_limit(client):
    codes = [client.post("/oauth/token", data={"grant_type": "x"}).status_code for _ in range(31)]
    assert codes[:30] == [400] * 30 and codes[30] == 429


def test_deny(client):
    cid = register(client).json()["client_id"]
    res = decide(client, authorize(client, cid), "deny")
    assert res.status_code == 200
    q = parse_qs(urlsplit(href(res)).query)
    assert q == {"error": ["access_denied"], "state": ["st123"]}
    db = sqlite3.connect(db_path())
    assert db.execute("SELECT COUNT(*) FROM oauth_tokens").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM oauth_codes").fetchone()[0] == 0


def test_scopes(client):
    read = get_token(client, "read")[0].json()["access_token"]
    ok = call(client, read, "list_tasks", {})
    assert ok["isError"] is False
    bad = call(client, read, "create_task", {"lane": "personal", "title": "x"})
    assert bad["isError"] is True and "403" in bad["content"][0]["text"]
    assert len(rpc(client, read, "tools/list").json()["result"]["tools"]) == len(mcp.TOOLS)
    write = get_token(client, "write")[0].json()["access_token"]
    made = call(client, write, "create_task", {"lane": "company", "title": "x"})
    assert made["isError"] is False


def test_lane_tokens_unchanged_and_oauth_not_on_api(client):
    assert rpc(client, LUCY, "tools/list").status_code == 200
    client.post("/api/tasks/personal", json={"title": "p"}, headers={"Authorization": f"Bearer {LUCY}"})
    client.post("/api/tasks/company", json={"title": "c"}, headers={"Authorization": f"Bearer {LUCY}"})
    seen = call(client, LARA, "list_tasks", {})
    import json
    assert {t["lane"] for t in json.loads(seen["content"][0]["text"])} <= {"personal"}
    tok = get_token(client)[0].json()["access_token"]
    r = client.get("/api/tasks/personal", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


def test_401_header_revoked_expired(client):
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r.status_code == 401
    h = r.headers["www-authenticate"]
    assert 'resource_metadata="' in h and "/.well-known/oauth-protected-resource" in h
    assert client.get("/mcp").status_code == 401
    tok = get_token(client)[0].json()["access_token"]
    assert rpc(client, tok, "ping").status_code == 200
    from app import db
    conn = sqlite3.connect(db.db_path())
    conn.execute("UPDATE oauth_tokens SET revoked_at = '2020-01-01T00:00:00+00:00'")
    conn.commit()
    assert rpc(client, tok, "ping").status_code == 401
    conn.execute("UPDATE oauth_tokens SET revoked_at = NULL, expires_at = '2020-01-01T00:00:00+00:00'")
    conn.commit()
    assert rpc(client, tok, "ping").status_code == 401


def test_only_hash_stored_and_cli(client, capsys):
    tok = get_token(client)[0].json()["access_token"]
    from app import cli, db
    conn = sqlite3.connect(db.db_path())
    dump = " ".join(str(v) for row in conn.execute("SELECT * FROM oauth_tokens") for v in row)
    assert tok not in dump and hashlib.sha256(tok.encode()).hexdigest() in dump
    assert cli.main(["oauth-list"]) == 0
    out = capsys.readouterr().out
    assert "probe-lucy" in out and tok not in out
    assert "lucy" in out
    assert cli.main(["oauth-revoke", "1"]) == 0
    assert rpc(client, tok, "ping").status_code == 401
