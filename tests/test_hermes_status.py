"""Hermes status page, tested against a fake Hermes server (no real Hermes)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app import hermes_status
from tests.test_mcp_dispatch import client, env, hook  # noqa: F401

KEY = "fake-api-server-key"


class FakeHermes:
    def __init__(self):
        self.sessions = {"sessions": [{"id": "s1", "title": "1+1 질문", "source": "webhook", "last_active": "2026-12-07T10:00:00"}]}
        self.seen = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.seen.append((self.path, self.headers.get("Authorization")))
                if self.path == "/health":
                    return self.send(200, {"status": "ok", "platform": "hermes-agent", "version": "0.23.6"})
                if self.path.startswith("/api/sessions"):
                    if self.headers.get("Authorization") != f"Bearer {KEY}":
                        return self.send(401, {"error": {"code": "gateway_auth_failed"}})
                    return self.send(200, outer.sessions)
                self.send(404, {})

            def send(self, code, body):
                raw = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def fake(monkeypatch):
    f = FakeHermes()
    monkeypatch.setenv("FIXER_HERMES_URL", f.url)
    monkeypatch.delenv("FIXER_HERMES_API_KEY", raising=False)
    yield f
    f.close()


def test_up_without_key_shows_health_only(client, fake):  # noqa: F811
    t = client.get("/hermes").text
    assert 'data-hermes-state="up"' in t and "0.23.6" in t
    assert 'data-sessions-note="no_key"' in t and "1+1 질문" not in t
    assert all(path == "/health" for path, _ in fake.seen)  # no key: sessions never asked


def test_up_with_key_lists_sessions(client, fake, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FIXER_HERMES_API_KEY", KEY)
    t = client.get("/hermes").text
    assert "1+1 질문" in t and "webhook" in t and "data-sessions" in t
    fake.sessions = {"sessions": []}
    assert "data-empty" in client.get("/hermes").text


def test_wrong_key_is_denied(client, fake, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FIXER_HERMES_API_KEY", "wrong")
    t = client.get("/hermes").text
    assert 'data-sessions-note="denied"' in t and 'data-hermes-state="up"' in t
    assert "wrong" not in t


def test_down_shows_no_answer(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FIXER_HERMES_URL", "http://127.0.0.1:1")  # nothing listens
    r = client.get("/hermes")
    assert r.status_code == 200 and "응답 없음" in r.text and 'data-hermes-state="down"' in r.text


def test_only_get_requests_and_page_needs_no_write(client, fake, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FIXER_HERMES_API_KEY", KEY)
    client.get("/hermes")
    assert {p.split("?")[0] for p, _ in fake.seen} == {"/health", "/api/sessions"}


def test_parser_accepts_list_and_junk():
    assert hermes_status._sessions([{"session_id": "a", "preview": "hi"}])[0]["title"] == "hi"
    assert hermes_status._sessions({"data": ["x", {"id": "b"}]})[0]["id"] == "b"
    assert hermes_status._sessions("junk") == []


def test_nav_link(client, fake):  # noqa: F811
    assert 'href="/hermes"' in client.get("/hermes").text


def test_hermes_times_and_titles(client, monkeypatch):
    import re
    from app import hermes_status
    long_q = "가" * 80
    sessions = [
        {"id": "a", "title": "", "preview": long_q, "last_active": 1796859433.12},
        {"id": "b", "title": "짧은 제목", "started_at": "2026-12-10T12:05:00Z"},
        {"id": "c", "title": "x", "updated_at": "not a time"},
        {"id": "d", "title": "y", "created_at": 1796859433},
    ]
    monkeypatch.setattr(hermes_status, "fetch", lambda: {"state": "up", "version": "1", "sessions_state": "ok",
                        "sessions": hermes_status._sessions({"sessions": sessions})})
    t = client.get("/hermes").text
    assert not re.search(r"\d{9,}", t)  # no raw epoch number
    assert "12/10 21:05 KST" in t  # ISO 12:05 UTC is 21:05 KST
    assert "12/10 " in t and t.count("<time") == 3
    assert "가" * 60 + "…" in t and "가" * 61 not in t
    assert "<td>—</td>" in t


def test_to_iso_bad_values():
    from app.hermes_status import to_iso
    for bad in (None, "", "abc", True, float("nan"), -5, 0):
        assert to_iso(bad) == ""
    assert to_iso(1796859433.12) == to_iso("1796859433.12") == to_iso(1796859433)
    assert to_iso("2026-12-10T12:05:00Z") == "2026-12-10T12:05:00+00:00"


def test_hermes_page_ok_without_default_rules_file(client, fake, tmp_path, monkeypatch):  # noqa: F811
    from app import mcp
    monkeypatch.setattr(mcp, "OPS_RULES_DEFAULT", tmp_path / "nope.md")
    assert client.get("/hermes").status_code == 200
