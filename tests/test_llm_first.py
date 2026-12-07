"""FIXER_QUESTION_ROUTE=llm: FIXER asks an OpenAI-compatible endpoint once; it answers easy questions or hands to Lucy."""

import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app import db, question_route
from tests.test_flow import WH_SECRET, webhook_on, wh  # noqa: F401
from tests.test_hermes import ask
from tests.test_mcp_dispatch import LARA, LUCY, client, env, hook, make, mcp  # noqa: F401

QA_KEY = "fake-qa-key-FFF666"


class FakeLLM:
    def __init__(self):
        self.reply = '{"action": "answer", "text": "logs/ 폴더입니다"}'
        self.calls: list[dict] = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.calls.append({"path": self.path, "headers": dict(self.headers), "body": json.loads(raw)})
                if outer.reply is None:
                    self.send_response(500)
                    self.end_headers()
                    return
                out = json.dumps({"choices": [{"message": {"content": outer.reply}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def llm(monkeypatch, wh):  # noqa: F811
    f = FakeLLM()
    webhook_on(monkeypatch, wh)
    monkeypatch.setenv("FIXER_QUESTION_ROUTE", "llm")
    monkeypatch.setenv("FIXER_QA_LLM_URL", f.url)
    monkeypatch.setenv("FIXER_QA_LLM_KEY", QA_KEY)
    monkeypatch.setenv("FIXER_QA_LLM_MODEL", "auto")
    monkeypatch.setattr(question_route, "_spawn", lambda fn, *a: fn(*a))  # run inline in tests
    yield f
    f.srv.shutdown()
    f.srv.server_close()


def test_llm_answers_easy_question(client, wh, llm):  # noqa: F811
    _, t = mcp(client, LUCY, "create_task", lane="personal", title="로그 정리", body="로그는 logs/ 폴더")
    _, q = ask(client, LARA, task_id=t["id"])
    got = db.get_question(q["id"])
    assert got["status"] == "answered" and got["answer"] == "(무료 LLM) logs/ 폴더입니다"
    assert wh.calls == []  # Lucy not woken
    c = llm.calls[0]
    assert c["path"] == "/v1/chat/completions" and c["headers"]["Authorization"] == f"Bearer {QA_KEY}"
    assert c["body"]["model"] == "auto" and "로그는 logs/ 폴더" in c["body"]["messages"][1]["content"]
    assert "llm" in client.get("/events").text


@pytest.mark.parametrize("reply", ['{"action": "escalate", "reason": "머지 요청"}', "모르겠어요", None,
                                   '{"action": "answer", "text": ""}'])
def test_llm_hands_to_lucy(client, wh, llm, reply):  # noqa: F811
    llm.reply = reply
    _, q = ask(client, LARA, title="이 PR 머지해도 돼?")
    got = db.get_question(q["id"])
    assert got["status"] == "open" and got["route_to"] == "lucy"
    assert len(wh.calls) == 1 and wh.calls[0]["body"]["question_id"] == q["id"]
    if reply and "머지 요청" in reply:
        assert "무료 LLM: 머지 요청" in got["body"]
    assert question_route.fallback_pass(datetime.now(timezone.utc) + timedelta(hours=1)) == 0  # sent once


def test_llm_fenced_json_is_parsed(client, wh, llm):  # noqa: F811
    llm.reply = '답:\n```json\n{"action": "answer", "text": "CI 끝날 때까지 기다리면 됩니다"}\n```'
    _, q = ask(client, LARA)
    assert db.get_question(q["id"])["answer"] == "(무료 LLM) CI 끝날 때까지 기다리면 됩니다"


def test_company_question_skips_llm(client, wh, llm):  # noqa: F811
    _, t = mcp(client, LUCY, "create_task", lane="company", title="회사 일")
    ask(client, LUCY, task_id=t["id"])
    assert llm.calls == [] and len(wh.calls) == 1


def test_secrets_are_not_sent_to_llm(client, wh, llm, monkeypatch):  # noqa: F811
    _, q = ask(client, LARA, body=f"키는 {LARA} 입니다")
    assert LARA not in json.dumps(llm.calls[0]["body"], ensure_ascii=False)


def test_late_llm_answer_does_not_reopen_lucy_question(client, wh, llm, monkeypatch):  # noqa: F811
    held = []
    monkeypatch.setattr(question_route, "_spawn", lambda fn, *a: held.append((fn, a)))
    _, q = ask(client, LARA)
    assert question_route.fallback_pass(datetime.now(timezone.utc) + timedelta(minutes=11)) == 1
    fn, a = held[0]
    fn(*a)  # the slow LLM finally answers
    got = db.get_question(q["id"])
    assert got["status"] == "open" and got["route_to"] == "lucy" and len(wh.calls) == 1


def test_llm_route_needs_url(client, wh, monkeypatch):  # noqa: F811
    webhook_on(monkeypatch, wh)
    monkeypatch.setenv("FIXER_QUESTION_ROUTE", "llm")
    ask(client, LARA)
    assert len(wh.calls) == 1
