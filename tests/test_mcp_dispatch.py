import json
import logging
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from app import db, tachikoma
from app.app import create_app

LUCY, LARA, MOTOKO = "fake-lucy-AAA111", "fake-lara-BBB222", "fake-motoko-CCC333"
HOOK_SECRET = "fake-hook-secret-ZZZ999"
COMPANY_SECRET = "fake-company-hook-YYY888"


class FakeHook:
    def __init__(self, status=200, body=None):
        self.body = body
        self.calls: list[dict] = []
        self.status = status
        self.jobs: dict[str, tuple[int, dict | None]] = {}  # job id -> (http code, JSON body)
        self.get_calls: list[dict] = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                outer.calls.append({"auth": self.headers.get("Authorization"), "ua": self.headers.get("User-Agent"), "body": json.loads(self.rfile.read(n))})
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                out = outer.body if outer.body is not None else json.dumps({"job_id": f"job-{len(outer.calls)}"}).encode()
                self.wfile.write(out)

            def do_GET(self):
                outer.get_calls.append({"path": self.path, "auth": self.headers.get("Authorization"),
                                        "ua": self.headers.get("User-Agent")})
                code, data = outer.jobs.get(self.path.rsplit("/", 1)[-1], (404, {"error": "not found"}))
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(data).encode() if data is not None else b"")

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}/hooks/run"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def hook():
    h = FakeHook()
    yield h
    h.close()


@pytest.fixture
def env(tmp_path, monkeypatch, hook):
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path / "d"))
    monkeypatch.setenv("FIXER_LUCY_TOKEN", LUCY)
    monkeypatch.setenv("FIXER_LARA_TOKEN", LARA)
    monkeypatch.setenv("FIXER_MOTOKO_TOKEN", MOTOKO)
    monkeypatch.setenv("FIXER_HOOK_URL", hook.url)
    monkeypatch.setenv("FIXER_HOOK_SECRET", HOOK_SECRET)
    monkeypatch.setenv("FIXER_HOOK_URL_COMPANY", hook.url)  # company stub must ignore it
    monkeypatch.setenv("FIXER_HOOK_SECRET_COMPANY", COMPANY_SECRET)
    monkeypatch.setenv("FIXER_DISPATCH", "0")
    return tmp_path / "d"


@pytest.fixture
def client(env):
    return TestClient(create_app())


_id = [0]


def mcp(client, token, name, **args):
    _id[0] += 1
    hdr = {"Authorization": f"Bearer {token}"} if token else {}
    r = client.post("/mcp", headers=hdr, json={"jsonrpc": "2.0", "id": _id[0], "method": "tools/call",
                                                "params": {"name": name, "arguments": args}})
    if r.status_code != 200:
        return r.status_code, None
    res = r.json()["result"]
    return (403 if res["isError"] and json.loads(res["content"][0]["text"])["code"] == 403 else 200
            if not res["isError"] else json.loads(res["content"][0]["text"])["code"]), json.loads(res["content"][0]["text"])


def test_health_open(client):
    assert client.get("/health").status_code == 200


def test_mcp_handshake_and_tools(client):
    h = {"Authorization": f"Bearer {LUCY}"}
    r = client.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                              "params": {"protocolVersion": "2025-06-18"}})
    assert r.json()["result"]["serverInfo"]["name"] == "fixer"
    assert client.post("/mcp", headers=h, json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    r = client.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {t["name"] for t in r.json()["result"]["tools"]}
    assert names >= {"list_tasks", "get_task", "create_task", "update_task", "approve_plan", "claim_task", "report_result"}


def test_mcp_auth_and_lanes(client):
    assert mcp(client, None, "list_tasks", lane="personal")[0] == 401
    assert mcp(client, "wrong", "list_tasks", lane="personal")[0] == 401
    # Lucy: both lanes
    code, p = mcp(client, LUCY, "create_task", lane="personal", title="p1")
    assert code == 200
    code, c = mcp(client, LUCY, "create_task", lane="company", title="c1")
    assert code == 200
    assert mcp(client, LUCY, "get_task", id=p["id"])[0] == 200
    assert mcp(client, LUCY, "get_task", id=c["id"])[0] == 200
    assert len(mcp(client, LUCY, "list_tasks")[1]) == 2
    # Lara: no company
    assert mcp(client, LARA, "list_tasks", lane="company")[0] == 403
    assert mcp(client, LARA, "get_task", id=c["id"])[0] == 403
    assert mcp(client, LARA, "create_task", lane="company", title="x")[0] == 403
    assert mcp(client, LARA, "update_task", id=c["id"], title="x")[0] == 403
    assert [t["lane"] for t in mcp(client, LARA, "list_tasks")[1]] == ["personal"]
    # Motoko: no personal
    assert mcp(client, MOTOKO, "list_tasks", lane="personal")[0] == 403
    assert mcp(client, MOTOKO, "get_task", id=p["id"])[0] == 403
    assert mcp(client, MOTOKO, "create_task", lane="personal", title="x")[0] == 403
    assert [t["lane"] for t in mcp(client, MOTOKO, "list_tasks")[1]] == ["company"]
    # no write leaked
    assert mcp(client, LUCY, "get_task", id=c["id"])[1]["title"] == "c1"
    assert len(mcp(client, LUCY, "list_tasks", lane="company")[1]) == 1
    # lane change refused
    assert mcp(client, LUCY, "update_task", id=p["id"], lane="company")[0] == 400


def test_empty_env_token_is_invalid(client, monkeypatch):
    monkeypatch.setenv("FIXER_LARA_TOKEN", "")
    r = client.post("/mcp", headers={"Authorization": "Bearer "},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401


def test_report_result_lanes(client):
    _, p = mcp(client, LUCY, "create_task", lane="personal", title="p")
    _, c = mcp(client, LUCY, "create_task", lane="company", title="c")
    assert mcp(client, LARA, "report_result", id=c["id"], result="done")[0] == 403
    assert mcp(client, MOTOKO, "report_result", id=p["id"], result="done")[0] == 403
    code, t = mcp(client, LARA, "report_result", id=p["id"], result="done", job_id="j1", pr_url="https://x/pr/1", note="ok")
    assert code == 200 and t["status"] == "done" and t["pr_url"] == "https://x/pr/1" and t["job_id"] == "j1"
    code, t = mcp(client, MOTOKO, "report_result", id=c["id"], result="failed")
    assert code == 200 and t["status"] == "failed"
    assert mcp(client, LUCY, "get_task", id=c["id"])[1]["status"] == "failed"


def test_claim_one_running_per_bot(client):
    _, a = mcp(client, LUCY, "create_task", lane="personal", title="a", triage="now")
    _, b = mcp(client, LUCY, "create_task", lane="personal", title="b", triage="now")
    _, held = mcp(client, LUCY, "create_task", lane="personal", title="h", triage="later")
    assert mcp(client, LARA, "claim_task", id=a["id"])[1]["status"] == "running"
    assert mcp(client, LARA, "claim_task", id=a["id"])[0] == 200  # confirm
    assert mcp(client, LARA, "claim_task", id=b["id"])[0] == 409  # one running per bot
    assert mcp(client, LARA, "claim_task", id=held["id"])[0] == 409
    _, c = mcp(client, LUCY, "create_task", lane="company", title="c", triage="now")
    assert mcp(client, LARA, "claim_task", id=c["id"])[0] == 403
    assert mcp(client, MOTOKO, "claim_task", id=c["id"])[0] == 200


def test_approve_plan_rules(client):
    _, t = mcp(client, LUCY, "create_task", lane="personal", title="p", triage="prep")
    assert t["status"] == "prep"
    assert mcp(client, MOTOKO, "approve_plan", id=t["id"])[0] == 403
    assert mcp(client, LARA, "approve_plan", id=t["id"])[1]["status"] == "approved"
    assert mcp(client, LARA, "approve_plan", id=t["id"])[0] == 409


def make(client, lane="personal", repo="menkinds/fixer", **kw):
    r = client.post("/api/tasks", headers={"Authorization": f"Bearer {LUCY}"},
                    json={"lane": lane, "title": kw.pop("title", "Fix it"), "triage": "now", "repo": repo, **kw})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def row(env, tid):
    c = sqlite3.connect(env / "fixer.db")
    c.row_factory = sqlite3.Row
    return dict(c.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone())


def past(env, tid):
    """Move next_attempt_at into the past, as if the backoff time went by."""
    c = sqlite3.connect(env / "fixer.db")
    c.execute("UPDATE tasks SET next_attempt_at = '2000-01-01T00:00:00+00:00' WHERE id = ?", (tid,))
    c.commit()
    c.close()


def test_dispatch_off_never_posts(client, env, hook):
    tid = make(client)
    assert tachikoma.run_pass() == 1
    assert tachikoma.run_pass() == 0
    assert hook.calls == []
    r = row(env, tid)
    assert r["status"] == "new" and r["job_id"] is None and r["dispatch_status"] == "shadow"


def test_dispatch_on_posts_once(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    tid = make(client, body="details here")
    tachikoma.run_pass()
    tachikoma.run_pass()
    assert len(hook.calls) == 1
    call = hook.calls[0]
    assert call["auth"] == f"Bearer {HOOK_SECRET}"
    assert call["ua"] == "fixer-tachikoma/0.3" and "Python-urllib" not in call["ua"]
    assert call["body"]["create_pr"] is True and call["body"]["thread"] == tid
    assert call["body"]["repo"] == "menkinds/fixer"
    assert "Fix it" in call["body"]["prompt"] and "details here" in call["body"]["prompt"]
    assert HOOK_SECRET not in json.dumps(call["body"])
    r = row(env, tid)
    assert r["status"] == "running" and r["job_id"] == "job-1" and r["dispatch_status"] == "sent" and r["dispatched_at"]
    # more passes, and a new app process, still do not repost
    tachikoma.run_pass()
    assert len(hook.calls) == 1


def test_prompt_field_wins(client, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    make(client, prompt="Do exactly this")
    tachikoma.run_pass()
    sent = hook.calls[0]["body"]["prompt"]
    assert sent.startswith("Do exactly this")  # spec kept as written; the /save section is appended
    assert sent.count("## Save before you finish (required, every job)") == 1


def test_approved_task_is_sent_and_prep_is_not(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    h = {"Authorization": f"Bearer {LUCY}"}
    prep = client.post("/api/tasks", headers=h, json={"lane": "personal", "title": "pp", "triage": "prep",
                                                       "repo": "menkinds/fixer"}).json()["id"]
    held = client.post("/api/tasks", headers=h, json={"lane": "personal", "title": "hh", "triage": "later",
                                                       "repo": "menkinds/fixer"}).json()["id"]
    tachikoma.run_pass()
    assert hook.calls == []
    client.post(f"/api/tasks/{prep}/approve", headers=h)
    tachikoma.run_pass()
    assert len(hook.calls) == 1 and hook.calls[0]["body"]["thread"] == prep
    assert row(env, held)["status"] == "held"


def test_no_repo_is_blocked(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    tid = make(client, repo=None)
    tachikoma.run_pass()
    assert hook.calls == []
    r = row(env, tid)
    assert r["status"] == "new" and r["dispatch_status"] == "blocked" and r["job_id"] is None


def test_missing_secret_no_call(client, env, hook, monkeypatch, caplog):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    monkeypatch.setenv("FIXER_HOOK_SECRET", "")
    tid = make(client)
    with caplog.at_level(logging.INFO):
        tachikoma.run_pass()
    assert hook.calls == [] and row(env, tid)["status"] == "new"
    assert "FIXER_HOOK_SECRET" in caplog.text


def test_one_running_personal_slot(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    a, b = make(client, title="a"), make(client, title="b")
    tachikoma.run_pass()
    assert len(hook.calls) == 1
    assert {row(env, a)["status"], row(env, b)["status"]} == {"running", "new"}


def test_failure_retry_then_escalate(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    hook.status = 500
    tid = make(client)
    for n in (1, 2):
        tachikoma.run_pass()
        r = row(env, tid)
        assert r["status"] == "new" and r["retry_count"] == n and r["job_id"] is None
        assert r["next_attempt_at"]
        tachikoma.run_pass()  # backoff has not passed: no new POST
        assert len(hook.calls) == n
        past(env, tid)
    tachikoma.run_pass()
    assert row(env, tid)["status"] == "escalated" and row(env, tid)["retry_count"] == 3
    tachikoma.run_pass()
    assert len(hook.calls) == 3


def test_403_note_has_status_and_code(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    hook.status = 403
    hook.body = b"<html>" + b"x" * 5000 + b"</html> error code: 1010"
    tid = make(client)
    tachikoma.run_pass()
    note = row(env, tid)["dispatch_note"]
    assert "403" in note and "1010" in note
    assert len(note) < 120 and HOOK_SECRET not in note and "Bearer" not in note and "<" not in note


def test_403_note_without_code(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    hook.status = 403
    hook.body = b"<html>forbidden</html>"
    tid = make(client)
    tachikoma.run_pass()
    assert row(env, tid)["dispatch_note"].startswith("hook call failed: HTTPError 403 [request ")


def test_company_is_stub(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    tid = make(client, lane="company", repo="menkinds/other")
    tachikoma.run_pass()
    tachikoma.run_pass()
    assert hook.calls == []
    r = row(env, tid)
    assert r["dispatch_status"] == "stubbed" and r["status"] == "new" and r["job_id"] is None


def test_personal_body_has_no_company_data(client, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    make(client, lane="company", title="COMPANY-SECRET-TITLE", body="COMPANY-BODY")
    make(client, title="mine")
    tachikoma.run_pass()
    assert len(hook.calls) == 1
    assert "COMPANY" not in json.dumps(hook.calls[0]["body"])


def test_tick_loop_sends(env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    monkeypatch.setattr(tachikoma, "TICK_SECONDS", 0.2)
    with TestClient(create_app()) as c:
        make(c)
        tachikoma.kick()
        for _ in range(50):
            if hook.calls:
                break
            threading.Event().wait(0.1)
    assert len(hook.calls) == 1


def test_no_secrets_in_logs_or_db(client, env, hook, monkeypatch, caplog):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    with caplog.at_level(logging.INFO):
        mcp(client, LUCY, "create_task", lane="personal", title="s", triage="now", repo="menkinds/fixer")
        tachikoma.run_pass()
        make(client, lane="company")
        tachikoma.run_pass()
        mcp(client, LARA, "list_tasks", lane="company")
    secrets = [HOOK_SECRET, COMPANY_SECRET, LUCY, LARA, MOTOKO]
    for s in secrets:
        assert s not in caplog.text
    raw = (env / "fixer.db").read_bytes()
    for s in secrets:
        assert s.encode() not in raw


def test_init_db_migrates_old_schema(tmp_path, monkeypatch):
    from app import db
    d = tmp_path / "old"
    d.mkdir()
    c = sqlite3.connect(d / "fixer.db")
    c.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, lane TEXT NOT NULL, title TEXT NOT NULL, body TEXT,"
              " status TEXT NOT NULL DEFAULT 'new', triage TEXT, source_key TEXT, created_at TEXT NOT NULL,"
              " updated_at TEXT NOT NULL)")
    c.commit()
    c.close()
    monkeypatch.setenv("FIXER_DATA_DIR", str(d))
    db.init_db()
    db.init_db()  # idempotent
    cols = {r[1] for r in sqlite3.connect(d / "fixer.db").execute("PRAGMA table_info(tasks)")}
    assert {"repo", "prompt", "job_id", "dispatch_status", "dispatched_at", "retry_count"} <= cols


def test_ui_brand_is_fixer(client):
    for path in ("/", "/personal"):
        html = client.get(path).text
        assert "FIXER</title>" in html
        if path == "/":  # the home page has no header; it shows the 타치코마 agent card
            assert "<header>" not in html
        else:
            assert 'class="brand" aria-label="FIXER 작업 흐름">FIXER<' in html and "타치코마" not in html


def test_ui_repo_on_held_task_not_sent(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    r = client.post("/personal/tasks", data={"title": "t", "triage": "later"}, follow_redirects=False)
    tid = [t for t in db.list_tasks("personal") if t["title"] == "t"][0]["id"]
    r2 = client.post(f"/personal/tasks/{tid}", data={"title": "t", "triage": "later", "repo": "menkinds/fixer"})
    assert r2.status_code == 200
    tachikoma.run_pass()
    assert hook.calls == []
    assert row(env, tid)["status"] == "held" and row(env, tid)["repo"] == "menkinds/fixer"
