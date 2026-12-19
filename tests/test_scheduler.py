import dataclasses
import sqlite3
import threading
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import db, scheduler, tachikoma
from app.app import create_app
from app.config import load_settings
from tests.test_mcp_dispatch import (LARA, LUCY, client, env, hook, make, mcp, past, row)  # noqa: F401

PR = "https://github.com/menkinds/fixer/pull/14"
RESET = 1796187000  # 2026-12-02 13:50 KST
RESET_ISO = "2026-12-02T04:50:00+00:00"
LIMIT_JOB = {
    "status": "failed",
    "error": "Claude 종료 코드 1: You've hit your 5-hour limit · resets 1:50pm (Asia/Seoul)",
    "summary": "You've hit your 5-hour limit · resets 1:50pm (Asia/Seoul)",
    "pr_url": None,
    "quota": {"status": "rejected", "five_hour": {"utilization": 1.0, "resets_at": RESET},
              "seven_day": {"utilization": 0.55, "resets_at": 1796752800}},
}


def set_clock(monkeypatch, iso):
    monkeypatch.setattr(db, "_now", lambda: iso)


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")


def sent(client, env, hook, on, **kw):
    tid = make(client, **kw)
    tachikoma.run_pass()
    assert row(env, tid)["job_id"] == f"job-{len(hook.calls)}"
    return tid


def test_disabled_scheduler_thread_runs_but_ticks_nothing(monkeypatch, env):
    monkeypatch.setenv("FIXER_ENABLED", "0")
    calls = []
    monkeypatch.setattr(scheduler, "tick", lambda: calls.append(1))
    try:
        assert scheduler.start(load_settings()) is True
        assert scheduler._thread is not None and scheduler._thread.is_alive()
        threading.Event().wait(0.2)
        assert calls == []
    finally:
        scheduler.stop()


def test_enabled_scheduler_loop_polls(env, hook, on, monkeypatch):
    monkeypatch.setenv("FIXER_ENABLED", "1")
    with TestClient(create_app()) as c:
        tid = sent(c, env, hook, None)
        scheduler.stop()  # the 30 s minimum is too slow for a test: restart with a 1 s interval
        monkeypatch.setattr(scheduler, "interval", lambda: 1)  # the 30 s minimum is too slow for a test
        scheduler.start(load_settings())
        hook.jobs["job-1"] = (200, {"status": "done", "pr_url": PR, "summary": "ok"})
        for _ in range(50):
            if row(env, tid)["status"] == "done":
                break
            threading.Event().wait(0.1)
        assert scheduler._thread is not None
    assert row(env, tid)["status"] == "done" and scheduler._thread is None


def test_done_sets_pr_url_once(client, env, hook, on):
    tid = sent(client, env, hook, on)
    hook.jobs["job-1"] = (200, {"status": "running"})
    assert scheduler.poll_once() == 0 and row(env, tid)["status"] == "running"
    hook.jobs["job-1"] = (200, {"status": "done", "pr_url": PR, "summary": "x" * 900})
    assert scheduler.poll_once() == 1
    r = row(env, tid)
    assert r["status"] == "done" and r["pr_url"] == PR and len(r["result_note"]) == 500
    call = hook.get_calls[-1]
    assert call["path"] == "/api/jobs/job-1" and call["auth"].startswith("Bearer ") and "fixer-tachikoma" in call["ua"]
    assert scheduler.poll_once() == 0 and row(env, tid)["status"] == "done"
    assert len(hook.calls) == 1


def test_poll_runs_when_dispatch_off(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    tid = sent(client, env, hook, None)
    monkeypatch.setenv("FIXER_DISPATCH", "0")
    hook.jobs["job-1"] = (200, {"status": "done", "pr_url": PR})
    scheduler.tick()
    assert row(env, tid)["status"] == "done"


def test_hook_errors_leave_task(client, env, hook, on):
    tid = sent(client, env, hook, on)
    hook.jobs["job-1"] = (503, {"error": "down"})
    scheduler.poll_once()
    hook.jobs["job-1"] = (200, None)
    scheduler.poll_once()
    r = row(env, tid)
    assert r["status"] == "running" and r["retry_count"] == 0


def test_usage_limit_waits_then_resumes_once(client, env, hook, on, monkeypatch):
    tid = sent(client, env, hook, on)
    other = make(client, title="other")
    hook.jobs["job-1"] = (200, LIMIT_JOB)
    set_clock(monkeypatch, "2026-12-02T01:00:00+00:00")
    assert scheduler.poll_once() == 1
    r = row(env, tid)
    assert (r["dispatch_status"], r["retry_count"], r["claimed_by"], r["status"]) == ("waiting_limit", 0, None, "new")
    assert r["next_attempt_at"] == RESET_ISO and r["resume_status"] == "new" and r["job_id"] == "job-1"
    # the lane slot is free: the other task goes out, the waiting task does not
    tachikoma.run_pass()
    assert len(hook.calls) == 2 and hook.calls[1]["body"]["thread"] == other
    assert row(env, tid)["dispatch_status"] == "waiting_limit"
    # finish the other task so the slot is free again; still no POST before the reset
    hook.jobs["job-2"] = (200, {"status": "done"})
    scheduler.tick()
    scheduler.tick()
    assert len(hook.calls) == 2
    # after the reset: exactly one POST, claimed through claim_task
    set_clock(monkeypatch, "2026-12-02T05:00:00+00:00")
    scheduler.tick()
    assert len(hook.calls) == 3 and hook.calls[2]["body"]["thread"] == tid
    r = row(env, tid)
    assert r["status"] == "running" and r["dispatch_status"] == "sent" and r["job_id"] == "job-3"
    assert r["next_attempt_at"] is None and r["retry_count"] == 0
    scheduler.tick()
    tachikoma.run_pass()
    assert len(hook.calls) == 3


def test_restart_mid_claim_no_second_post(client, env, hook, on, monkeypatch):
    tid = sent(client, env, hook, on)
    hook.jobs["job-1"] = (200, LIMIT_JOB)
    set_clock(monkeypatch, "2026-12-02T05:00:00+00:00")
    scheduler.poll_once()
    db.claim_task(tid, "lara", sending=True)  # a process died after the claim
    assert row(env, tid)["job_id"] is None and row(env, tid)["resume_status"] == "new"
    scheduler.tick()
    tachikoma.run_pass()
    assert len(hook.calls) == 1
    # the stale-send guard frees the lane after 60 seconds, with a counted failure
    set_clock(monkeypatch, "2026-12-02T05:05:00+00:00")
    scheduler.poll_once()
    r = row(env, tid)
    assert r["status"] == "new" and r["retry_count"] == 1 and r["dispatch_status"] == "failed" and r["claimed_by"] is None


def test_generic_failure_backoff_then_escalate(client, env, hook, on, monkeypatch):
    tid = sent(client, env, hook, on)
    for n in (1, 2, 3):
        hook.jobs[f"job-{n}"] = (200, {"status": "failed", "error": "git clone 실패: x", "quota": {"status": "allowed"}})
        scheduler.poll_once()
        r = row(env, tid)
        assert r["retry_count"] == n and r["dispatch_status"] == "failed" and r["claimed_by"] is None
        if n < 3:
            assert r["status"] == "new" and r["next_attempt_at"] > db._now()
            tachikoma.run_pass()
            assert len(hook.calls) == n  # backoff: no new POST
            past(env, tid)
            tachikoma.run_pass()
            assert len(hook.calls) == n + 1
    assert row(env, tid)["status"] == "escalated"
    tachikoma.run_pass()
    assert len(hook.calls) == 3


def test_backoff_values(monkeypatch, env):
    assert [db.backoff_seconds(n) for n in (1, 2, 3, 4)] == [60, 300, 900, 900]
    monkeypatch.setenv("FIXER_RETRY_BACKOFF_SECONDS", "5,10")
    assert [db.backoff_seconds(n) for n in (1, 2, 3)] == [5, 10, 10]


def test_timeout_fails_keeps_pr(client, env, hook, on):
    tid = sent(client, env, hook, on)
    hook.jobs["job-1"] = (200, {"status": "timeout", "error": "시간 한도(30분) 초과", "pr_url": PR})
    scheduler.poll_once()
    r = row(env, tid)
    assert r["status"] == "failed" and r["pr_url"] == PR and r["dispatch_status"] != "waiting_limit"
    assert r["result_note"] == "시간 한도(30분) 초과" and r["retry_count"] == 0
    tachikoma.run_pass()
    assert len(hook.calls) == 1


def test_three_404_then_retry(client, env, hook, on):
    tid = sent(client, env, hook, on)
    scheduler._not_found.clear()
    for _ in range(2):
        scheduler.poll_once()
    assert row(env, tid)["status"] == "running" and row(env, tid)["retry_count"] == 0
    scheduler.poll_once()
    assert row(env, tid)["retry_count"] == 1 and row(env, tid)["status"] == "new"


def test_limit_reset_choice():
    f = lambda d: scheduler.limit_reset_at(d, 100)  # noqa: E731
    seven = {"status": "failed", "error": "7-day limit reached", "quota": {
        "five_hour": {"utilization": 0.1, "resets_at": 1000}, "seven_day": {"utilization": 0.9, "resets_at": 2000}}}
    assert f(seven) == db.ts_from_unix(2000)
    only5 = {"status": "failed", "error": "hit your limit", "quota": {"five_hour": {"utilization": 0.5, "resets_at": 1000}}}
    assert f(only5) == db.ts_from_unix(1000)
    none = datetime.fromisoformat(f({"status": "failed", "error": "hit your limit"}))
    assert none > datetime.now(timezone.utc)
    assert not scheduler.is_usage_limit({"status": "failed", "error": "git clone 실패", "quota": {"status": "allowed"}})
    assert not scheduler.is_usage_limit({"status": "timeout", "error": "시간 한도(30분) 초과"})


def test_no_repo_blocked_and_company_not_sent(client, env, hook, on):
    a = make(client, repo=None)
    c = make(client, lane="company", repo="menkinds/other")
    scheduler.tick()
    scheduler.tick()
    assert hook.calls == []
    assert row(env, a)["dispatch_status"] == "blocked" and row(env, a)["dispatch_note"] == "repo is missing"
    assert row(env, c)["dispatch_status"] == "stubbed"


def test_max_concurrent(client, env, hook, on, monkeypatch):
    monkeypatch.setenv("FIXER_MAX_CONCURRENT", "2")
    for i in range(3):
        make(client, title=f"t{i}", repo=f"menkinds/r{i}")  # one job per repo: use distinct repos
    tachikoma.run_pass()
    assert len(hook.calls) == 2
    monkeypatch.setenv("FIXER_MAX_CONCURRENT", "9")
    with pytest.raises(ValueError):
        load_settings()


def test_config_validation(monkeypatch):
    from app.config import validate
    for k, v in (("FIXER_SCHEDULER_INTERVAL", "10"), ("FIXER_SCHEDULER_INTERVAL", "4000"),
                 ("FIXER_RETRY_BACKOFF_SECONDS", "a,b"), ("FIXER_LIMIT_FALLBACK_SECONDS", "0")):
        assert validate({k: v}) == [k]
    assert validate({}) == []


def test_ui_shows_waiting_limit(client, env, hook, on, monkeypatch):
    tid = sent(client, env, hook, on)
    hook.jobs["job-1"] = (200, LIMIT_JOB)
    scheduler.poll_once()
    for path in ("/personal", f"/personal/tasks/{tid}"):
        html = client.get(path).text
        assert "한도 대기" in html and "12-02 13:50" in html and 'data-lucide="clock"' in html


def test_old_db_gets_new_columns(tmp_path, monkeypatch):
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
    cols = {r[1] for r in sqlite3.connect(d / "fixer.db").execute("PRAGMA table_info(tasks)")}
    assert {"next_attempt_at", "resume_status"} <= cols


def test_multi_repo_task_sends_extra_repos_and_keeps_their_prs(client, env, hook, on):
    tid = sent(client, env, hook, on, extra_repos=["menkinds/nas-runner", "menkinds/fixer"])
    body = hook.calls[0]["body"]
    assert body["repo"] == "menkinds/fixer" and body["extra_repos"] == ["menkinds/nas-runner"]
    extra = [{"repo": "menkinds/nas-runner", "pr_url": "https://github.com/menkinds/nas-runner/pull/3", "commit_sha": "abc"},
             {"repo": "bad repo", "pr_url": "x"}]
    hook.jobs["job-1"] = (200, {"status": "done", "pr_url": PR, "summary": "ok", "extra_prs": extra})
    assert scheduler.poll_once() == 1
    t = db.get_task(tid)
    assert t["status"] == "done" and t["extra_prs"] == [extra[0]]
    assert "nas-runner/pull/3" in client.get(f"/personal/tasks/{tid}").text


def test_single_repo_task_sends_no_extra_repos(client, env, hook, on):
    sent(client, env, hook, on)
    assert "extra_repos" not in hook.calls[0]["body"]


def test_runner_restart_is_a_free_retry(client, env, hook, on):
    # the NAS shut down mid-job: claude-runner marks it failed at start; FIXER sends again at once, uncounted
    tid = sent(client, env, hook, on)
    for n in (1, 2, 3, 4):
        hook.jobs[f"job-{n}"] = (200, {"status": "failed", "error": "컨테이너가 다시 시작되어 중단됨",
                                       "quota": {"status": "allowed"}})
        assert scheduler.poll_once() == 1
        r = row(env, tid)
        assert (r["status"], r["retry_count"], r["next_attempt_at"], r["claimed_by"]) == ("new", 0, None, None)
        tachikoma.run_pass()
        assert len(hook.calls) == n + 1  # no backoff: sent again right away


def test_lucy_silence_goes_to_owner(client, env, monkeypatch):
    from app import question_route
    q = db.create_lucy_question("personal", "lara", "어느 쪽으로 할까요?", None, None, "menkinds/fixer", None)
    old = db.create_lucy_question("personal", "lara", "오래된 질문", None, None, "menkinds/fixer", None)
    hermes = db.create_lucy_question("personal", "lara", "헤르메스가 보는 중", None, None, None, None)
    db.mark_sent_to_hermes(hermes["id"])
    with db.immediate() as conn:
        conn.execute("UPDATE questions SET created_at = '2026-01-01T00:00:00+00:00' WHERE id IN (?, ?)",
                     (old["id"], hermes["id"]))
    monkeypatch.delenv("FIXER_LUCY_TIMEOUT_MIN", raising=False)
    assert question_route.owner_fallback_pass() == 1
    assert db.get_question(old["id"])["status"] == "escalated"
    assert db.get_question(q["id"])["status"] == "open"  # still within 120 minutes
    assert db.get_question(hermes["id"])["status"] == "open"  # Hermes' own timeout handles it first
    owner = db.list_owner_questions("open")
    assert [o["title"] for o in owner] == ["오래된 질문"] and "120분" in owner[0]["body"]
    assert question_route.owner_fallback_pass() == 0  # once
    monkeypatch.setenv("FIXER_LUCY_TIMEOUT_MIN", "0")
    with db.immediate() as conn:
        conn.execute("UPDATE questions SET created_at = '2026-01-01T00:00:00+00:00' WHERE id = ?", (q["id"],))
    assert question_route.owner_fallback_pass() == 0  # off
