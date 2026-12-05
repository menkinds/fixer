import json
import logging
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app import db, scheduler, tachikoma, telegram
from tests.test_mcp_dispatch import client, env, hook, make, past, row  # noqa: F401

TOKEN = "123456789:FAKEtokenABCdefGHIjklMNOpqrSTUvwx"
CHAT = "-1009876543"


class FakeTelegram:
    def __init__(self, status=200):
        self.status = status
        self.calls: list[dict] = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                outer.calls.append({"path": self.path, "body": json.loads(self.rfile.read(n))})
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def tg(monkeypatch):
    t = FakeTelegram()
    monkeypatch.setattr(telegram, "API_BASE", t.url)
    yield t
    t.srv.shutdown()
    t.srv.server_close()


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("FIXER_TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("FIXER_TELEGRAM_CHAT_ID", CHAT)


@pytest.fixture
def dispatch(monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")


@pytest.mark.parametrize("token,chat", [("", ""), (TOKEN, ""), ("", CHAT), ("  ", CHAT)])
def test_channel_off_no_http(env, tg, monkeypatch, token, chat):
    monkeypatch.setenv("FIXER_TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setenv("FIXER_TELEGRAM_CHAT_ID", chat)
    assert telegram.send("hi") == telegram.DISABLED
    assert telegram.send("hi", "k") == telegram.DISABLED
    assert telegram.send("hi", api_base=tg.url) == telegram.DISABLED
    assert tg.calls == []


def test_send_posts_json(env, tg, on):
    assert telegram.send("hello") == telegram.SENT
    assert len(tg.calls) == 1
    c = tg.calls[0]
    assert c["path"] == f"/bot{TOKEN}/sendMessage"
    assert c["body"]["chat_id"] == CHAT and c["body"]["text"] == "hello"
    assert telegram.send("hello") == telegram.SENT  # no key: send every time
    assert len(tg.calls) == 2


def test_api_base_argument(env, tg, on):
    assert telegram.send("x", api_base=tg.url) == telegram.SENT
    assert len(tg.calls) == 1


def test_alert_key_once_per_seoul_day(env, tg, on, monkeypatch):
    monkeypatch.setattr(telegram, "seoul_today", lambda: "2026-12-05")
    assert telegram.send("a", "k1") == telegram.SENT
    assert telegram.send("a", "k1") == telegram.DUPLICATE
    assert len(tg.calls) == 1
    assert telegram.send("b", "k2") == telegram.SENT
    monkeypatch.setattr(telegram, "seoul_today", lambda: "2026-12-06")
    assert telegram.send("a", "k1") == telegram.SENT
    assert len(tg.calls) == 3


def test_seoul_day_boundary(monkeypatch):
    from datetime import datetime, timezone
    real = telegram.datetime

    class Fake(real):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 5, 15, 30, tzinfo=timezone.utc).astimezone(tz)  # 00:30 KST next day

    monkeypatch.setattr(telegram, "datetime", Fake)
    assert telegram.seoul_today() == "2026-12-06"


def fail_sends(client, env, hook, dispatch):
    hook.status = 500
    tid = make(client)
    for n in (1, 2, 3):
        tachikoma.run_pass()
        assert len(hook.calls) == n
        past(env, tid)
    return tid


def test_escalation_sends_one_alert(client, env, hook, tg, on, dispatch):
    tid = fail_sends(client, env, hook, dispatch)
    assert row(env, tid)["status"] == "escalated"
    assert len(tg.calls) == 1
    body = tg.calls[0]["body"]
    assert body["chat_id"] == CHAT and tid in body["text"] and "personal" in body["text"]
    assert TOKEN not in body["text"] and "prompt" not in body
    c = sqlite3.connect(env / "fixer.db")
    assert c.execute("SELECT alert_key FROM telegram_alerts").fetchall() == [(f"escalated:{tid}",)]
    scheduler.tick()
    tachikoma.run_pass()
    assert len(tg.calls) == 1 and len(hook.calls) == 3


def test_escalation_channel_off(client, env, hook, tg, dispatch, monkeypatch):
    monkeypatch.delenv("FIXER_TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("FIXER_TELEGRAM_CHAT_ID", raising=False)
    tid = fail_sends(client, env, hook, dispatch)
    assert row(env, tid)["status"] == "escalated"
    assert tg.calls == []


def test_escalation_via_poll(client, env, hook, tg, on, dispatch):
    tid = make(client)
    for n in (1, 2, 3):
        tachikoma.run_pass()
        hook.jobs[f"job-{n}"] = (200, {"status": "failed", "error": "git clone 실패: x", "quota": {"status": "allowed"}})
        scheduler.poll_once()
        past(env, tid)
    assert row(env, tid)["status"] == "escalated"
    assert len(tg.calls) == 1 and tg.calls[0]["body"]["text"].count(tid) == 1
    scheduler.poll_once()
    assert len(tg.calls) == 1


def test_telegram_500_keeps_escalated_no_leak(client, env, hook, tg, on, dispatch, caplog):
    tg.status = 500
    caplog.set_level(logging.DEBUG)
    tid = fail_sends(client, env, hook, dispatch)
    r = row(env, tid)
    assert r["status"] == "escalated"
    assert len(tg.calls) == 1
    scheduler.tick()  # must not raise
    assert row(env, tid)["status"] == "escalated"
    for h in logging.getLogger("fixer.telegram").handlers:
        assert h.filters  # masking filter attached
    text = caplog.text + json.dumps(r)
    assert TOKEN not in text and CHAT not in text
    assert "telegram send failed: HTTPError" in caplog.text


def test_log_masking_chat_id(monkeypatch, caplog, on):
    telegram.log.warning("bad url https://api.telegram.org/bot%s/sendMessage chat %s", TOKEN, CHAT)
    err = caplog.text
    assert TOKEN not in err and CHAT not in err and "/bot***/sendMessage" in err


def test_chat_id_scrubbed(on):
    assert CHAT not in tachikoma._scrub(f"x {CHAT} y")


def test_no_telegram_route(client):
    paths = {getattr(r, "path", "") for r in client.app.routes}
    assert not any("telegram" in p.lower() or "webhook" in p.lower() for p in paths)
