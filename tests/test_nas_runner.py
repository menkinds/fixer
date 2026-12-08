"""nas_runner client against a fake nas-runner server."""

import json
import threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app import nas_runner

TOKEN = "tok-123"


class State:
    run_code = 200
    run_body = {"started": True}
    result = {"status": "running", "exit_code": None, "finished_at": None, "output_tail": ""}
    posted = []
    queries = []


@pytest.fixture
def runner(monkeypatch):
    State.run_code, State.run_body, State.posted, State.queries = 200, {"started": True}, [], []
    State.result = {"status": "running", "exit_code": None, "finished_at": None, "output_tail": ""}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body):
            raw = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _auth(self):
            if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                self._send(401, {"error": "unauthorized", "reason": "토큰이 NAS_RUNNER_FIXER_TOKEN 과 다름"})
                return False
            return True

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if not self._auth():
                return
            assert self.path == "/api/fixer/run"
            State.posted.append(body)
            self._send(State.run_code, State.run_body)

        def do_GET(self):
            if not self._auth():
                return
            State.queries.append(self.path)
            self._send(200, State.result)

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("FIXER_NAS_RUNNER_URL", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setenv("FIXER_NAS_RUNNER_TOKEN", TOKEN)
    yield State
    srv.shutdown()


def _local(delta_sec):
    """NAS local time (+09:00) as the task log writes it, no zone."""
    return (datetime.now(nas_runner.nas_tz()) + timedelta(seconds=delta_sec)).strftime("%Y-%m-%d %H:%M:%S")


def test_start_returns_mark_and_status_running(runner):
    mark = nas_runner.start("bot-update-fixer")
    assert mark.startswith("bot-update-fixer|") and mark.endswith("+00:00")
    assert runner.posted == [{"name": "bot-update-fixer"}]
    assert nas_runner.status(mark)[0] == "running"
    assert runner.queries == ["/api/fixer/result?name=bot-update-fixer"]


def test_queued_counts_as_started(runner):
    runner.run_body = {"queued": True, "position": 2}
    assert nas_runner.start("bot-update-fixer").startswith("bot-update-fixer|")


def test_finished_after_mark_done_or_failed(runner):
    mark = nas_runner.start("bot-update-fixer")
    runner.result = {"status": "finished", "exit_code": 0, "finished_at": _local(5), "output_tail": "all good"}
    assert nas_runner.status(mark) == ("done", "all good")
    runner.result = {"status": "finished", "exit_code": 2, "finished_at": _local(5), "output_tail": "x" * 500}
    state, note = nas_runner.status(mark)
    assert state == "failed" and len(note) == 300


def test_finished_before_mark_is_still_running(runner):
    mark = nas_runner.start("bot-update-fixer")
    runner.result = {"status": "finished", "exit_code": 0, "finished_at": _local(-3600), "output_tail": "old"}
    assert nas_runner.status(mark)[0] == "running"


def test_queued_status_is_running(runner):
    mark = nas_runner.start("bot-update-fixer")
    runner.result = {"status": "queued", "exit_code": None, "finished_at": None, "output_tail": ""}
    assert nas_runner.status(mark)[0] == "running"


def test_409_counts_as_started(runner):
    runner.run_code, runner.run_body = 409, {"error": "already running"}
    assert nas_runner.start("bot-update-fixer").startswith("bot-update-fixer|")


def test_401_is_runner_error(runner, monkeypatch):
    monkeypatch.setenv("FIXER_NAS_RUNNER_TOKEN", "wrong")
    with pytest.raises(nas_runner.RunnerError) as e:
        nas_runner.start("bot-update-fixer")
    assert str(e.value) == "nas-runner HTTP 401: 토큰이 NAS_RUNNER_FIXER_TOKEN 과 다름" and "wrong" not in str(e.value)
    with pytest.raises(nas_runner.RunnerError):
        nas_runner.status("bot-update-fixer|2026-12-08T00:00:00+00:00")


def test_bad_mark_is_runner_error(runner):
    with pytest.raises(nas_runner.RunnerError):
        nas_runner.status("run1")


def test_old_finish_is_not_this_run_in_a_utc_container(runner, monkeypatch):
    # FIXER runs in UTC. A KST finish 10 minutes before the start must not count, even though
    # its clock digits are 9 hours "ahead" of UTC.
    monkeypatch.setenv("TZ", "UTC")
    mark = nas_runner.start("bot-update-fixer")
    runner.result = {"status": "finished", "exit_code": 0, "finished_at": _local(-600), "output_tail": "old"}
    assert nas_runner.status(mark)[0] == "running"
    runner.result["finished_at"] = _local(30)
    assert nas_runner.status(mark)[0] == "done"


def test_offset_setting(monkeypatch):
    monkeypatch.setenv("FIXER_NAS_RUNNER_UTC_OFFSET", "-05:00")
    assert nas_runner.nas_tz().utcoffset(None).total_seconds() == -5 * 3600
    monkeypatch.setenv("FIXER_NAS_RUNNER_UTC_OFFSET", "junk")
    assert nas_runner.nas_tz().utcoffset(None).total_seconds() == 9 * 3600
