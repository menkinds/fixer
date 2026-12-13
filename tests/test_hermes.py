"""Hermes role: server-side permissions, escalation, Hermes-first question routing, 10-minute fallback to Lucy."""

import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app import mcp as mcp_mod
from app import question_route, scheduler
from tests.test_flow import WH_SECRET, webhook_on, wh  # noqa: F401
from tests.test_mcp_dispatch import LARA, LUCY, MOTOKO, client, env, hook, make, mcp  # noqa: F401

HERMES = "fake-hermes-DDD444"
HERMES_SECRET = "fake-hermes-webhook-EEE555"


class FakeHermes:
    """Records each POST with headers and the raw body."""

    def __init__(self, status=202):
        self.calls: list[dict] = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.calls.append({"headers": dict(self.headers), "raw": raw, "body": json.loads(raw)})
                self.send_response(status)
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}/webhooks/fixer"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def hermes_wh():
    h = FakeHermes()
    yield h
    h.close()


@pytest.fixture(autouse=True)
def hermes_token(monkeypatch):
    monkeypatch.setenv("FIXER_HERMES_TOKEN", HERMES)


def route_on(monkeypatch, hermes_wh):
    monkeypatch.setenv("FIXER_QUESTION_ROUTE", "hermes")
    monkeypatch.setenv("FIXER_HERMES_WEBHOOK_URL", hermes_wh.url)
    monkeypatch.setenv("FIXER_HERMES_WEBHOOK_SECRET", HERMES_SECRET)


def ask(client, token, **kw):
    kw.setdefault("title", "로그 파일이 어디 있나요?")
    return mcp(client, token, "ask_lucy", **kw)


# ---- permissions: allowed ---------------------------------------------------

def test_hermes_reads_personal_only(client):
    _, p = mcp(client, LUCY, "create_task", lane="personal", title="개인 일")
    _, c = mcp(client, LUCY, "create_task", lane="company", title="회사 일")
    code, rows = mcp(client, HERMES, "list_tasks")
    assert code == 200 and [r["id"] for r in rows] == [p["id"]]
    assert mcp(client, HERMES, "list_tasks", lane="company")[0] == 403
    assert mcp(client, HERMES, "get_task", id=p["id"])[0] == 200
    assert mcp(client, HERMES, "get_task", id=c["id"])[0] == 403


def test_hermes_creates_follow_up_task_with_triage_now(client):
    code, t = mcp(client, HERMES, "create_task", lane="personal", title="다시 실행", triage="now")
    assert code == 200 and t["triage"] == "now"
    code, t2 = mcp(client, HERMES, "create_task", lane="personal", title="triage 없음")
    assert code == 200 and t2["triage"] == "now"  # forced
    assert mcp(client, HERMES, "create_task", lane="personal", title="x", triage="later")[0] == 403
    assert mcp(client, HERMES, "create_task", lane="company", title="x")[0] == 403
    page = client.get("/events").text
    assert "hermes" in page and "다시 실행" in page


def test_hermes_answers_simple_question_and_logs_event(client):
    _, q = ask(client, LARA)
    code, rows = mcp(client, HERMES, "list_questions")
    assert code == 200 and [r["id"] for r in rows] == [q["id"]]
    code, out = mcp(client, HERMES, "answer_question", id=q["id"], action="close", answer="logs/ 폴더입니다")
    assert code == 200 and out["question"]["status"] == "answered"
    assert out["question"]["answer"] == "(Hermes) logs/ 폴더입니다"
    code, ev = mcp(client, HERMES, "report_event", kind="ci", result="info", note="CI 대기 중")
    assert code == 200 and ev["actor"] == "hermes"
    page = client.get("/events").text
    assert "hermes" in page and "answer_question" in page


# ---- permissions: blocked ---------------------------------------------------

def test_hermes_cannot_call_other_tools(client):
    _, q = ask(client, LARA)
    _, t = mcp(client, LUCY, "create_task", lane="personal", title="a")
    for name, _, _ in mcp_mod.TOOLS:
        if name in mcp_mod.HERMES_TOOLS:
            continue
        code, out = mcp(client, HERMES, name, id=t["id"], title="x", result="ok", kind="other")
        assert code == 403, name
    # nothing changed by the blocked calls
    assert mcp(client, LUCY, "get_task", id=t["id"])[1]["status"] == "new"
    assert mcp(client, LUCY, "list_questions", to="owner")[1] == []


def test_hermes_tool_list_is_limited(client):
    r = client.post("/mcp", headers={"Authorization": f"Bearer {HERMES}"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert {t["name"] for t in r.json()["result"]["tools"]} == set(mcp_mod.HERMES_TOOLS)
    names = {t[0] for t in mcp_mod.TOOLS}
    for forbidden in ("ask_owner", "withdraw_owner_question", "approve_plan", "close_task", "update_task"):
        assert forbidden in names and forbidden not in mcp_mod.HERMES_TOOLS


def test_hermes_question_limits(client):
    _, q = ask(client, LARA)
    for action in ("follow_up", "escalate"):
        assert mcp(client, HERMES, "answer_question", id=q["id"], action=action, answer="x")[0] == 403
    assert mcp(client, HERMES, "answer_question", id=q["id"], action="close")[0] == 400  # answer needed
    assert mcp(client, HERMES, "list_questions", to="owner")[0] == 403
    _, c = ask(client, MOTOKO, title="회사 질문")
    assert mcp(client, HERMES, "list_questions")[1] != [] and all(
        r["lane"] == "personal" for r in mcp(client, HERMES, "list_questions")[1])
    assert mcp(client, HERMES, "answer_question", id=c["id"], action="close", answer="x")[0] == 403
    assert mcp(client, HERMES, "escalate_to_lucy", id=c["id"], note="r")[0] == 403


def test_hermes_event_kinds_are_limited(client):
    for kind in ("pr_merged", "deploy", "pr_closed", "repo", "cloudflare", "plan_approved", "task_closed"):
        assert mcp(client, HERMES, "report_event", kind=kind, result="ok")[0] == 403, kind
    _, c = mcp(client, LUCY, "create_task", lane="company", title="회사 일")
    assert mcp(client, HERMES, "report_event", kind="other", result="info", task_id=c["id"])[0] == 403


def test_hermes_token_is_mcp_only_and_others_cannot_escalate(client):
    h = {"Authorization": f"Bearer {HERMES}"}
    assert client.get("/api/tasks?lane=personal", headers=h).status_code == 403
    assert client.post("/api/questions", json={"title": "x"}, headers=h).status_code == 403
    _, q = ask(client, LARA)
    for tok in (LUCY, LARA, MOTOKO):
        assert mcp(client, tok, "escalate_to_lucy", id=q["id"], note="r")[0] == 403


def test_empty_hermes_token_never_matches(client, monkeypatch):
    monkeypatch.setenv("FIXER_HERMES_TOKEN", "")
    assert mcp(client, "", "list_tasks")[0] == 401


# ---- escalation -------------------------------------------------------------

def test_escalate_to_lucy_fires_lucy_webhook_once(client, wh, monkeypatch):
    _, q = ask(client, LARA)
    webhook_on(monkeypatch, wh)
    code, out = mcp(client, HERMES, "escalate_to_lucy", id=q["id"], note="머지 관련이라 올립니다")
    assert code == 200 and out["route_to"] == "lucy" and "Hermes 메모: 머지 관련이라 올립니다" in out["body"]
    assert len(wh.calls) == 1
    assert wh.calls[0]["auth"] == f"Bearer {WH_SECRET}"
    assert wh.calls[0]["body"]["event"] == "question_asked" and wh.calls[0]["body"]["question_id"] == q["id"]
    assert mcp(client, HERMES, "escalate_to_lucy", id=q["id"], note="again")[0] == 409  # no second webhook
    assert len(wh.calls) == 1
    assert mcp(client, HERMES, "answer_question", id=q["id"], action="close", answer="x")[0] == 409
    # Lucy still answers it
    assert mcp(client, LUCY, "answer_question", id=q["id"], action="close", answer="ok")[0] == 200


def test_hermes_escalate_to_lucy_needs_note(client, wh, monkeypatch):
    _, q = ask(client, LARA)
    webhook_on(monkeypatch, wh)
    for kw in ({}, {"note": ""}, {"note": "   "}):
        code, out = mcp(client, HERMES, "escalate_to_lucy", id=q["id"], **kw)
        assert code == 400 and "note" in str(out)
    assert len(wh.calls) == 0
    import app.db as db
    row = db.get_question(q["id"])
    assert row["route_to"] != "lucy" and row["status"] == "open"
    assert mcp(client, HERMES, "escalate_to_lucy", id=q["id"], note="이유")[0] == 200


def test_escalate_unknown_and_answered(client):
    assert mcp(client, HERMES, "escalate_to_lucy", id="nope", note="r")[0] == 404
    _, q = ask(client, LARA)
    mcp(client, HERMES, "answer_question", id=q["id"], action="close", answer="done")
    assert mcp(client, HERMES, "escalate_to_lucy", id=q["id"], note="r")[0] == 409


# ---- routing and 10-minute fallback ----------------------------------------

def test_default_route_goes_to_lucy(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    monkeypatch.setenv("FIXER_HERMES_WEBHOOK_URL", hermes_wh.url)
    monkeypatch.setenv("FIXER_HERMES_WEBHOOK_SECRET", HERMES_SECRET)  # route setting stays default (lucy)
    ask(client, LARA)
    assert len(wh.calls) == 1 and hermes_wh.calls == []


def test_question_goes_to_hermes_first_with_signature(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    _, q = ask(client, LARA)
    assert wh.calls == [] and len(hermes_wh.calls) == 1
    c = hermes_wh.calls[0]
    h = {k.lower(): v for k, v in c["headers"].items()}
    assert h["x-webhook-signature-v2"] == question_route.sign(HERMES_SECRET, h["x-webhook-timestamp"], c["raw"])
    assert abs(int(h["x-webhook-timestamp"]) - datetime.now(timezone.utc).timestamp()) < 60
    assert "authorization" not in h and HERMES_SECRET.encode() not in c["raw"]
    assert c["body"]["event"] == "question_asked" and c["body"]["question_id"] == q["id"]
    assert mcp(client, HERMES, "list_questions")[1][0]["route_to"] == "hermes"


def test_company_question_skips_hermes(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    ask(client, MOTOKO, title="회사 질문")
    assert hermes_wh.calls == [] and len(wh.calls) == 1


def test_hermes_down_goes_to_lucy_at_once(client, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    monkeypatch.setenv("FIXER_QUESTION_ROUTE", "hermes")
    monkeypatch.setenv("FIXER_HERMES_WEBHOOK_URL", "http://127.0.0.1:9/webhooks/fixer")  # nothing listens
    monkeypatch.setenv("FIXER_HERMES_WEBHOOK_SECRET", HERMES_SECRET)
    ask(client, LARA)
    assert len(wh.calls) == 1


def test_route_needs_both_hermes_values(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    monkeypatch.setenv("FIXER_QUESTION_ROUTE", "hermes")
    monkeypatch.setenv("FIXER_HERMES_WEBHOOK_URL", hermes_wh.url)  # secret missing
    ask(client, LARA)
    assert hermes_wh.calls == [] and len(wh.calls) == 1


def test_fallback_to_lucy_after_ten_minutes(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    _, q = ask(client, LARA)
    now = datetime.now(timezone.utc)
    assert question_route.fallback_pass(now + timedelta(minutes=9)) == 0 and wh.calls == []
    assert question_route.fallback_pass(now + timedelta(minutes=11)) == 1
    assert len(wh.calls) == 1 and wh.calls[0]["body"]["question_id"] == q["id"]
    assert wh.calls[0]["body"]["event"] == "question_asked"
    assert question_route.fallback_pass(now + timedelta(minutes=30)) == 0  # sent once only
    assert len(wh.calls) == 1
    assert mcp(client, HERMES, "list_questions")[1][0]["route_to"] == "lucy"


def test_fallback_timeout_is_configurable(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    monkeypatch.setenv("FIXER_HERMES_TIMEOUT_MIN", "3")
    ask(client, LARA)
    assert question_route.fallback_pass(datetime.now(timezone.utc) + timedelta(minutes=4)) == 1


def test_no_fallback_when_hermes_answered_or_escalated(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    _, a = ask(client, LARA, title="답할 질문")
    _, b = ask(client, LARA, title="올릴 질문")
    mcp(client, HERMES, "answer_question", id=a["id"], action="close", answer="답")
    assert mcp(client, HERMES, "escalate_to_lucy", id=b["id"], note="r")[0] == 200
    assert len(wh.calls) == 1  # the escalation only
    assert question_route.fallback_pass(datetime.now(timezone.utc) + timedelta(hours=1)) == 0
    assert len(wh.calls) == 1


def test_scheduler_tick_runs_fallback(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    ask(client, LARA)
    real = question_route.datetime

    class Later(real):
        @classmethod
        def now(cls, tz=None):
            return real.now(tz) + timedelta(minutes=11)

    monkeypatch.setattr(question_route, "datetime", Later)
    scheduler.tick()
    assert len(wh.calls) == 1 and wh.calls[0]["body"]["event"] == "question_asked"


def test_job_ended_still_goes_to_lucy_only(client, wh, hermes_wh, hook, monkeypatch):
    from app import tachikoma
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    make(client)
    tachikoma.run_pass()
    hook.jobs["job-1"] = (200, {"status": "done", "summary": "ok"})
    scheduler.poll_once()
    assert [c["body"]["event"] for c in wh.calls] == ["job_ended"] and hermes_wh.calls == []


# ---- deploy kit -------------------------------------------------------------

def test_deploy_kit_rules():
    import re
    from pathlib import Path

    kit = Path(__file__).resolve().parent.parent / "deploy" / "hermes"
    texts = {p.name: p.read_text() for p in kit.iterdir() if p.is_file()}
    assert {"docker-compose.yml", ".env.example", "config.yaml", "SOUL.md", "README.md"} <= set(texts)
    for name, text in texts.items():
        assert "docker.sock" not in text and not re.search(r"privileged:\s*true", text), name
        assert not re.search(r"\bch(mod|own)\b", text), name
        assert not re.search(r"\b(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.\d+\.\d+(\.\d+)?\b", text), name
    lines = texts[".env.example"].splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"([A-Z_]+)=", line)
        if m:
            assert lines[i - 1].startswith("# "), m.group(1)
    optional = {"HERMES_PAID_BASE_URL", "HERMES_PAID_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_ALLOWED_USERS",
                "HERMES_IMAGE_TAG"}
    for i, line in enumerate(lines):
        m = re.match(r"([A-Z_]+)=", line)
        if m and m.group(1) in optional:
            assert "optional" in lines[i - 1].lower(), m.group(1)
    for key in ("FIXER_URL", "FIXER_HERMES_TOKEN", "FIXER_HERMES_WEBHOOK_SECRET", "HERMES_MODEL_BASE_URL"):
        assert key in texts[".env.example"]
    # the MCP include list in config.yaml equals the server allow-list
    for tool in mcp_mod.HERMES_TOOLS:
        assert f"- {tool}" in texts["config.yaml"], tool
    for word in ("머지", "권한", "삭제", "비밀", ".env", "NAS", "회사"):
        assert word in texts["SOUL.md"], word


def test_hermes_escalates_to_muse_first():
    import re
    from pathlib import Path

    kit = Path(__file__).resolve().parent.parent / "deploy" / "hermes"
    soul = (kit / "SOUL.md").read_text()
    cfg = (kit / "config.yaml").read_text()
    assert "escalate_to_muse" in soul
    # the fixer webhook prompt is the block after "prompt: |" up to "deliver:"
    m = re.search(r"prompt: \|\n(.*?)\n\s*deliver:", cfg, re.S)
    assert m
    prompt = m.group(1)
    assert "escalate_to_muse" in prompt
    assert "answer_question" in prompt
    # escalate_to_lucy must not be the default escalation
    assert "아니면 escalate_to_lucy" not in prompt
    lucy_lines = [ln for ln in prompt.splitlines() if "escalate_to_lucy" in ln]
    assert lucy_lines and all("머지" in ln and "배포" in ln and "위험" in ln for ln in lucy_lines)
    # SOUL.md: the Lucy section lists only the high-risk items, and the old default rule is gone
    assert "escalate_to_lucy를 부르고 note에 이유를 한 줄 적는다.\n- 머지" not in soul
    lucy = soul.split("### 반드시 루시에게 올리는 것")[1].split("## 하면 안 되는 것")[0]
    for word in ("머지", "계정", "권한", "배포", "위험"):
        assert word in lucy, word
    assert "판단이 어렵" not in lucy
