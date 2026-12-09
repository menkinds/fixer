import base64
import hashlib
import json
import logging
import time

import pytest
from fastapi.testclient import TestClient

from app import attachments, db, oauth, tachikoma
from app.app import create_app
from app.logging_setup import MaskingFilter
from tests.test_mcp_dispatch import LARA, LUCY, MOTOKO  # noqa: F401


def h(token):
    return {"Authorization": f"Bearer {token}"}

IMGS = {
    "image/jpeg": ("a.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 20 + b"\xff\xd9"),
    "image/png": ("a.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 20),
    "image/webp": ("a.webp", b"RIFF\x1a\x00\x00\x00WEBPVP8 " + b"\x00" * 10),
    "image/gif": ("a.gif", b"GIF89a" + b"\x00" * 20),
}
JPG = IMGS["image/jpeg"][1]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path / "d"))
    monkeypatch.setenv("FIXER_LUCY_TOKEN", LUCY)
    monkeypatch.setenv("FIXER_LARA_TOKEN", LARA)
    monkeypatch.setenv("FIXER_MOTOKO_TOKEN", MOTOKO)
    for k in ("FIXER_ATTACHMENT_MAX_BYTES", "FIXER_ATTACHMENT_MAX_COUNT", "FIXER_ATTACHMENT_TTL_SECONDS",
              "FIXER_ATTACHMENT_SIGN_SECRET", "FIXER_PUBLIC_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path / "d"


@pytest.fixture
def client(env):
    with TestClient(create_app()) as c:
        yield c


def mk(lane="personal"):
    return db.create_task(lane, "t")["id"]


def up(c, tid, files, lane="personal"):
    return c.post(f"/{lane}/tasks/{tid}/attachments",
                  files=[("images", (n, d, "application/octet-stream")) for n, d in files], follow_redirects=False)


def test_each_type_stored(client, env):
    tid = mk()
    for mime, (name, data) in IMGS.items():
        assert up(client, tid, [(name, data)]).status_code == 303
    rows = {a["mime"]: a for a in attachments.list_for_task(tid)}
    assert set(rows) == set(IMGS)
    for mime, (name, data) in IMGS.items():
        a = rows[mime]
        assert a["size"] == len(data) and a["sha256"] == hashlib.sha256(data).hexdigest()
        p = env / "attachments" / tid / (a["id"] + attachments.SUFFIX[mime])
        assert p.read_bytes() == data and a["filename"] == name


def test_bad_inputs(client, env):
    tid = mk()
    r = up(client, tid, [("x.jpg", b"hello not an image")])
    assert r.status_code == 415 and attachments.list_for_task(tid) == []
    r = up(client, tid, [("x.png", JPG)])  # extension lies
    assert r.status_code == 415
    assert not (env / "attachments" / tid).exists() or not list((env / "attachments" / tid).iterdir())


def test_size_and_count_limits(client, env, monkeypatch):
    tid = mk()
    monkeypatch.setenv("FIXER_ATTACHMENT_MAX_BYTES", "30")
    assert up(client, tid, [("b.jpg", JPG + b"\x00" * 10)]).status_code == 413
    monkeypatch.delenv("FIXER_ATTACHMENT_MAX_BYTES")
    big = JPG + b"\x00" * attachments.MAX_BYTES_DEFAULT
    assert up(client, tid, [("b.jpg", big)]).status_code == 413
    for i in range(10):
        assert up(client, tid, [(f"{i}.jpg", JPG)]).status_code == 303
    assert up(client, tid, [("11.jpg", JPG)]).status_code == 400
    assert attachments.count(tid) == 10


def test_ui_create_all_or_nothing(client, env):
    r = client.post("/personal/tasks", data={"title": "with imgs"},
                    files=[("images", ("a.jpg", JPG, "image/jpeg")), ("images", ("b.jpg", b"text", "image/jpeg"))])
    assert r.status_code == 415
    assert [t for t in db.list_tasks("personal") if t["title"] == "with imgs"] == []
    r = client.post("/personal/tasks", data={"title": "ok"}, files=[("images", ("a.jpg", JPG, "image/jpeg"))],
                    follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/personal"  # saved: straight to the inbox
    tid = [t for t in db.list_tasks("personal") if t["title"] == "ok"][0]["id"]
    assert attachments.count(tid) == 1
    # a form without a file still works
    r = client.post("/personal/tasks", data={"title": "plain"}, follow_redirects=False)
    assert r.status_code == 303


def test_ui_page_thumb_and_delete(client, env):
    tid = mk()
    up(client, tid, [("pic.png", IMGS["image/png"][1])])
    a = attachments.list_for_task(tid)[0]
    page = client.get(f"/personal/tasks/{tid}").text
    assert "pic.png" in page and f"/personal/tasks/{tid}/attachments/{a['id']}" in page and "sig=" not in page
    r = client.get(f"/personal/tasks/{tid}/attachments/{a['id']}")
    assert r.status_code == 200 and r.content == IMGS["image/png"][1] and r.headers["content-type"] == "image/png"
    assert client.get(f"/company/tasks/{tid}/attachments/{a['id']}").status_code == 404
    other = mk()
    assert client.get(f"/personal/tasks/{other}/attachments/{a['id']}").status_code == 404
    assert client.post(f"/personal/tasks/{other}/attachments/{a['id']}/delete", follow_redirects=False).status_code == 404
    path = attachments.path_of(a)
    assert path.exists()
    assert client.post(f"/personal/tasks/{tid}/attachments/{a['id']}/delete", follow_redirects=False).status_code == 303
    assert attachments.get(a["id"]) is None and not path.exists()


def test_api_download_auth(client):
    p, c = mk(), mk("company")
    ap = attachments.add_many(p, [("a.jpg", JPG)])[0]
    ac = attachments.add_many(c, [("a.jpg", JPG)])[0]
    u = f"/api/attachments/{ap['id']}"
    r = client.get(u)
    assert r.status_code == 401 and JPG not in r.content
    assert client.get(u, headers=h(LUCY)).content == JPG
    assert client.get(u, headers=h(LARA)).status_code == 200
    assert client.get(f"/api/attachments/{ac['id']}", headers=h(LARA)).status_code == 403
    assert client.get(u, headers=h(MOTOKO)).status_code == 403
    assert client.get(f"/api/attachments/{ac['id']}", headers=h(MOTOKO)).status_code == 200
    assert client.get(u, headers=h("wrong")).status_code == 401


def test_signed_url(client, env):
    t = mk()
    a, b = attachments.add_many(t, [("a.jpg", JPG), ("b.png", IMGS["image/png"][1])])
    url = attachments.signed_url(a["id"])
    assert url.startswith("https://fixer.effortlesslab.com/api/attachments/")
    path = url.split("fixer.effortlesslab.com", 1)[1]
    r = client.get(path)
    assert r.status_code == 200 and r.content == JPG
    assert (env / "attachment_sign.key").exists()
    exp, sig = path.split("exp=")[1].split("&sig=")
    base = f"/api/attachments/{a['id']}"
    bad = [f"{base}?exp={int(exp) + 1}&sig={sig}", f"{base}?exp={exp}&sig={'0' * len(sig)}",
           f"{base}?exp={exp}", f"{base}?sig={sig}", f"/api/attachments/{b['id']}?exp={exp}&sig={sig}"]
    old = attachments._sig(a["id"], int(time.time()) - 5)
    bad.append(f"{base}?exp={int(time.time()) - 5}&sig={old}")
    for u in bad:
        r = client.get(u)
        assert r.status_code in (401, 403) and r.content != JPG, u


def test_sign_secret_and_base_url(client, monkeypatch, env):
    monkeypatch.setenv("FIXER_ATTACHMENT_SIGN_SECRET", "fake-sign-secret-ZZZ")
    monkeypatch.setenv("FIXER_PUBLIC_BASE_URL", "https://x.example.test/")
    t = mk()
    a = attachments.add_many(t, [("a.jpg", JPG)])[0]
    url = attachments.signed_url(a["id"])
    assert url.startswith("https://x.example.test/api/attachments/")
    assert client.get(url.split("x.example.test", 1)[1]).status_code == 200
    assert not (env / "attachment_sign.key").exists()


def test_sig_masked_in_logs():
    f = MaskingFilter({})
    out = f.mask("GET /api/attachments/abc?exp=1&sig=deadbeef0123 ok")
    assert "deadbeef" not in out and "sig=***" in out and "exp=1" in out


def rpc(c, token, name, **args):
    r = c.post("/mcp", headers=h(token), json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                               "params": {"name": name, "arguments": args}})
    return r.json()["result"]


def txt(res):
    return json.loads(res["content"][0]["text"])


def test_mcp_flow(client):
    b64 = base64.b64encode(JPG).decode()
    res = rpc(client, LUCY, "create_task", lane="personal", title="img", attachments=[{"filename": "r.jpg", "data": b64}])
    assert not res["isError"]
    tid = txt(res)["id"]
    got = txt(rpc(client, LUCY, "get_task", id=tid))
    (a,) = got["attachments"]
    assert {"id", "filename", "mime", "size", "sha256", "created_at", "url"} <= set(a)
    assert a["filename"] == "r.jpg" and a["mime"] == "image/jpeg" and a["size"] == len(JPG)
    assert b64 not in json.dumps(got)
    r = client.get(a["url"].split("fixer.effortlesslab.com", 1)[1])
    assert r.status_code == 200 and r.content == JPG
    res = rpc(client, LUCY, "get_attachment", id=a["id"])
    img = [c for c in res["content"] if c["type"] == "image"][0]
    assert img["mimeType"] == "image/jpeg" and base64.b64decode(img["data"]) == JPG
    # update: add one, remove the first
    res = rpc(client, LUCY, "update_task", id=tid, attachments=[{"filename": "n.png", "data": base64.b64encode(IMGS["image/png"][1]).decode()}],
              remove_attachment_ids=[a["id"]])
    assert [x["filename"] for x in txt(res)["attachments"]] == ["n.png"]
    other = mk()
    oid = attachments.add_many(other, [("o.jpg", JPG)])[0]["id"]
    res = rpc(client, LUCY, "update_task", id=tid, remove_attachment_ids=[oid])
    assert res["isError"] and attachments.get(oid)
    # all or nothing on create
    res = rpc(client, LUCY, "create_task", lane="personal", title="bad-one",
              attachments=[{"filename": "r.jpg", "data": b64}, {"filename": "x.jpg", "data": base64.b64encode(b"nope").decode()}])
    assert res["isError"] and not [t for t in db.list_tasks("personal") if t["title"] == "bad-one"]
    # lanes
    ct = mk("company")
    assert rpc(client, LARA, "create_task", lane="company", title="x", attachments=[])["isError"]
    ca = attachments.add_many(ct, [("c.jpg", JPG)])[0]["id"]
    assert rpc(client, LARA, "get_attachment", id=ca)["isError"]
    assert rpc(client, MOTOKO, "get_attachment", id=ca)["isError"] is False
    assert rpc(client, LUCY, "get_attachment", id="0" * 32)["isError"]


def test_oauth_scope_constants():
    assert "get_attachment" in oauth.READ_TOOLS and "create_task" not in oauth.READ_TOOLS


def test_read_scope_blocked(client):
    from app import mcp
    b64 = base64.b64encode(JPG).decode()
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
           "params": {"name": "create_task", "arguments": {"lane": "personal", "title": "z",
                                                           "attachments": [{"filename": "a.jpg", "data": b64}]}}}
    out = mcp.handle(msg, db.LANES, "read")
    assert out["result"]["isError"] and not [t for t in db.list_tasks("personal") if t["title"] == "z"]
    a = attachments.add_many(mk(), [("a.jpg", JPG)])[0]
    msg["params"] = {"name": "get_attachment", "arguments": {"id": a["id"]}}
    out = mcp.handle(msg, db.LANES, "read")
    assert not out["result"]["isError"] and out["result"]["content"][-1]["type"] == "image"


def test_prompt_section(client):
    t = db.create_task("personal", "goal", "ctx", "now", "menkinds/fixer")
    assert attachments.HEADING not in tachikoma.build_prompt(t)
    attachments.add_many(t["id"], [("ref one.png", IMGS["image/png"][1])])
    p = tachikoma.build_prompt(t)
    assert p.count(attachments.HEADING) == 1 and "ref one.png" in p
    assert "/api/attachments/" in p and "curl" in p and "Never commit" in p and "/tmp/fixer-refs/" in p
    # a reused sent_prompt gets a fresh section, never two
    db.set_sent_prompt(t["id"], p)
    p2 = tachikoma.build_prompt(db.get_task(t["id"]))
    assert p2.count(attachments.HEADING) == 1
    # no attachments left: section gone
    for a in attachments.list_for_task(t["id"]):
        attachments.delete(t["id"], a["id"])
    assert attachments.HEADING not in tachikoma.build_prompt(db.get_task(t["id"]))


def test_old_db_gets_table(env):
    import sqlite3
    from app.db import _SCHEMA
    env.mkdir(parents=True)
    c = sqlite3.connect(env / "fixer.db")
    c.executescript(_SCHEMA.read_text(encoding="utf-8").split("-- Image attachments")[0])  # schema before this feature
    assert not c.execute("SELECT name FROM sqlite_master WHERE name='attachments'").fetchone()
    c.commit(); c.close()
    db.init_db()
    c = sqlite3.connect(env / "fixer.db")
    assert c.execute("SELECT name FROM sqlite_master WHERE name='attachments'").fetchone()


def test_inline_prompt_has_bytes_and_budget(client, monkeypatch):
    tid = mk()
    a = attachments.add_many(tid, [("a.jpg", JPG)])[0]
    p = attachments.prompt_section(tid, inline=True)
    assert base64.b64encode(JPG).decode() in p and "base64 -d" in p and "/api/attachments/" not in p
    # the stored (non-inline) section keeps only the URL
    assert base64.b64encode(JPG).decode() not in attachments.prompt_section(tid)
    # over budget: falls back to the URL
    monkeypatch.setenv("FIXER_ATTACHMENT_INLINE_MAX_BYTES", "1")
    p = attachments.prompt_section(tid, inline=True)
    assert base64.b64encode(JPG).decode() not in p and f"/api/attachments/{a['id']}" in p
    monkeypatch.setenv("FIXER_ATTACHMENT_INLINE_MAX_BYTES", "0")
    assert "base64 -d" not in attachments.prompt_section(tid, inline=True)


def test_send_personal_payload_carries_image(client, monkeypatch):
    monkeypatch.setenv("FIXER_HOOK_SECRET", "s")
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    t = db.create_task("personal", "goal", "ctx", "now", "menkinds/fixer")
    attachments.add_many(t["id"], [("a.jpg", JPG)])
    sent = {}
    monkeypatch.setattr(tachikoma, "_post_hook", lambda url, secret, payload: sent.update(payload) or "job1")
    db.claim_task  # noqa: B018 - claim happens inside send_personal
    assert tachikoma.send_personal(db.get_task(t["id"])) is True
    b64 = base64.b64encode(JPG).decode()
    assert b64 in sent["prompt"]
    assert b64 not in db.get_task(t["id"])["sent_prompt"]
