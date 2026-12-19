"""Scheduler: polls hook jobs that Tachikoma sent, and resumes work after a usage limit.

The thread always starts. Each tick reads FIXER_ENABLED and FIXER_SCHEDULER_INTERVAL
(settings_store: db > env > default). FIXER_ENABLED=0 (default): the tick does nothing.
FIXER_ENABLED=1: the thread ticks every FIXER_SCHEDULER_INTERVAL seconds.
Each tick (a) polls the hook for personal tasks that wait for a result, then
(b) when FIXER_DISPATCH=1, runs a Tachikoma pass so due tasks are sent again.
Company tasks are never polled or sent here.
"""

import json
import os
import threading
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from . import automerge, db, flow, lucy_webhook, question_route, questions, settings_store, tachikoma, telegram, usage
from .config import DEFAULTS, Settings, load_settings
from .logging_setup import get_logger

log = get_logger("fixer.scheduler")

STALE_SEND_SECONDS = 60
NOT_FOUND_LIMIT = 3
_not_found: dict[tuple[str, str], int] = {}  # (task id, job id) -> consecutive 404 count
_observed = False  # set by poll_once when a job GET gave a quota object
_tick_lock = threading.Lock()
_stop = threading.Event()
_thread: threading.Thread | None = None


def job_url(job_id: str) -> str:
    """Status URL on the hook origin. FIXER_HOOK_URL gives the origin, else the default hook."""
    parts = urlsplit(settings_store.get("FIXER_HOOK_URL") or tachikoma.DEFAULT_HOOK_URL)
    return f"{parts.scheme}://{parts.netloc}/api/jobs/{job_id}"


def fetch_job(job_id: str) -> tuple[int, dict | None]:
    """GET the job. Return (http status, JSON dict or None). Raise on a network error."""
    req = urllib.request.Request(
        job_url(job_id),
        headers={"Authorization": f"Bearer {os.environ.get('FIXER_HOOK_SECRET', '')}",
                 "User-Agent": tachikoma.USER_AGENT},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=tachikoma.HOOK_TIMEOUT) as resp:  # noqa: S310 - URL from .env
            code, raw = resp.status, resp.read(1 << 20)
    except urllib.error.HTTPError as e:
        code, raw = e.code, e.read(1 << 20)
    try:
        data = json.loads(raw) if raw else None
    except ValueError:
        data = None
    return code, data if isinstance(data, dict) else None


def _text(data: dict, key: str) -> str:
    v = data.get(key)
    return v if isinstance(v, str) else ""


RUNNER_RESTARTED = "컨테이너가 다시 시작되어 중단됨"  # claude-runner fail_interrupted(): e.g. the NAS shut down mid-job


def is_usage_limit(data: dict) -> bool:
    quota = data.get("quota") if isinstance(data.get("quota"), dict) else {}
    if quota.get("status") == "rejected":
        return True
    text = f"{_text(data, 'error')} {_text(data, 'summary')}".lower()
    return ("hit your" in text and "limit" in text) or "5-hour limit" in text or "7-day limit" in text


def _window(quota: dict, name: str) -> tuple[float | None, float | None]:
    w = quota.get(name)
    if not isinstance(w, dict):
        return None, None
    reset, util = w.get("resets_at"), w.get("utilization")
    reset = reset if isinstance(reset, (int, float)) and not isinstance(reset, bool) and reset > 0 else None
    util = util if isinstance(util, (int, float)) and not isinstance(util, bool) else None
    return reset, util


def limit_reset_at(data: dict, fallback_seconds: int) -> str:
    """UTC ISO time when work may resume after a usage limit."""
    quota = data.get("quota") if isinstance(data.get("quota"), dict) else {}
    text = f"{_text(data, 'error')} {_text(data, 'summary')}".lower()
    five, five_use = _window(quota, "five_hour")
    seven, seven_use = _window(quota, "seven_day")
    if five and ("5-hour limit" in text or (five_use is not None and five_use >= 1.0)):
        return db.ts_from_unix(five)
    if seven and ("7-day limit" in text or (seven_use is not None and seven_use >= 1.0)):
        return db.ts_from_unix(seven)
    if five or seven:
        return db.ts_from_unix(five or seven)  # type: ignore[arg-type]
    return db.ts_after(fallback_seconds)


def _short(text: str, n: int = 500) -> str:
    return tachikoma._scrub(" ".join(text.split()))[:n]


def _alert_if_escalated(task: dict | None) -> None:
    if task and task["status"] == "escalated":
        telegram.alert_escalated(task)


_PARSE_KEYS = ("summary", "error", "result", "report", "output", "message")


def job_text(data: dict) -> str:
    """Join the text fields of a job object (no secret). Used to find the `## 질문` section."""
    parts = [v for k in _PARSE_KEYS if isinstance(v := data.get(k), str) and v.strip()]
    return tachikoma._scrub("\n\n".join(parts))


def apply_job(task: dict, data: dict, settings: Settings) -> str:
    """Map one hook job to a task change. Return a short word for logs and tests."""
    result = _apply_job(task, data, settings)
    if result in ("questions", "done", "failed", "retry") and _text(data, "status") in (
            "done", "failed", "timeout", "cancelled"):
        try:
            after = db.get_task(task["id"])
            if after is not None:
                automerge.on_job_end(after, result, _text(data, "summary"), job_text(data))
                for q in db.job_questions(task["id"], task["job_id"]):
                    if db.claim_webhook("q:" + q["id"]):  # one question_asked per question
                        question_route.notify_asked(db.get_question(q["id"]))
        except Exception as e:  # noqa: BLE001 - the webhook must not stop the scheduler
            log.warning("lucy webhook step failed: %s", type(e).__name__)
    return result


def _apply_job(task: dict, data: dict, settings: Settings) -> str:
    """Map one hook job to a task change. Return a short word for logs and tests."""
    tid, jid = task["id"], task["job_id"]
    status = _text(data, "status")
    pr_url = data.get("pr_url") if isinstance(data.get("pr_url"), str) else None
    error, summary = _short(_text(data, "error")), _short(_text(data, "summary"))
    branch = data.get("branch") if isinstance(data.get("branch"), str) and db._BASE.match(data["branch"]) else None
    ended = status in ("done", "failed", "timeout", "cancelled")
    limit = status == "failed" and is_usage_limit(data)
    if ended and isinstance(data.get("extra_prs"), list):
        db.set_extra_prs(tid, jid, data["extra_prs"])  # PRs in the other repositories of a multi-repo task
    if ended and not limit:
        found = questions.parse_questions(job_text(data))  # parse the full text, before the 500-character cut
        if found:
            db.apply_poll(tid, jid, "questions", pr_url=pr_url, note=summary or error or None, branch=branch,
                          job_result="done" if status == "done" else "failed", questions=found)
            return "questions"
    if status == "done":
        db.apply_poll(tid, jid, "done", pr_url=pr_url, note=summary or None, branch=branch)
        return "done"
    if status in ("timeout", "cancelled"):
        db.apply_poll(tid, jid, "failed", pr_url=pr_url, note=error or f"hook job {status}", branch=branch)
        return "failed"
    if status == "failed":
        if limit:
            db.apply_poll(tid, jid, "limit", note=error or summary,
                          next_at=limit_reset_at(data, settings.limit_fallback_seconds))
            return "limit"
        if RUNNER_RESTARTED in error:
            db.apply_poll(tid, jid, "interrupted", note=error)
            return "retry"
        _alert_if_escalated(db.apply_poll(tid, jid, "retry", note=error or summary or "hook job failed"))
        return "retry"
    return "wait"  # queued, running, or an unknown value: leave the task alone


def poll_once() -> int:
    """Poll the hook for every personal task that waits. Return how many tasks changed."""
    global _observed
    settings = load_settings()
    changed = 0
    _observed = False
    for task in db.list_pollable("personal"):
        tid, jid = task["id"], task["job_id"]
        try:
            if not jid:  # a send that never finished (crash mid-send)
                stale = db.ts_after(-STALE_SEND_SECONDS)
                after = db.apply_poll(tid, None, "stale_send", note="send did not finish", stale_before=stale)
                if after:
                    _alert_if_escalated(after)
                    changed += 1
                continue
            code, data = fetch_job(jid)
        except Exception as e:  # noqa: BLE001 - network error: try again next tick
            log.warning("poll of task %s failed: %s", tid, type(e).__name__)
            continue
        key = (tid, jid)
        if code == 404 and data is not None:
            _not_found[key] = _not_found.get(key, 0) + 1
            if _not_found[key] >= NOT_FOUND_LIMIT:
                _not_found.pop(key, None)
                after = db.apply_poll(tid, jid, "retry", note="hook job not found")
                if after:
                    _alert_if_escalated(after)
                    changed += 1
            continue
        _not_found.pop(key, None)
        if code != 200 or data is None:
            continue  # 5xx or an odd reply: unchanged
        if usage.observe(jid, data, settings):
            _observed = True
        if apply_job(task, data, settings) != "wait":
            changed += 1
    return changed


def observe_idle() -> None:
    """No job was read this tick: read quota from the newest personal job id. Change no task."""
    try:
        jid = db.latest_personal_job_id()
        if not jid:
            return
        code, data = fetch_job(jid)
        if code == 200 and data is not None:
            usage.observe(jid, data, load_settings())
    except Exception as e:  # noqa: BLE001 - usage is best effort
        log.warning("usage read failed: %s", type(e).__name__)


def tick() -> None:
    """One scheduler tick: poll, then re-dispatch when FIXER_DISPATCH=1."""
    with _tick_lock:
        try:
            db.touch_agent("tachikoma")
        except Exception as e:  # noqa: BLE001 - presence is best effort
            log.warning("tick mark failed: %s", type(e).__name__)
        question_route.fallback_pass()
        question_route.muse_fallback_pass()
        lucy_webhook.miu_timeout_pass()
        question_route.owner_fallback_pass()
        poll_once()
        lucy_webhook.resend_pass()  # an event Lucy did not claim: same event_id again (never raises)
        try:
            automerge.process_all()
        except Exception as e:  # noqa: BLE001 - the pipeline must not stop the tick
            log.warning("pipeline pass failed: %s", type(e).__name__)
        if not _observed:
            observe_idle()
        if load_settings().dispatch:
            tachikoma.run_pass()


def enabled() -> bool:
    """FIXER_ENABLED, read now (db > env > default), so a change applies on the next tick."""
    return settings_store.get("FIXER_ENABLED") == "1"


def interval() -> int:
    """FIXER_SCHEDULER_INTERVAL in seconds, read now. A bad value gives the default."""
    try:
        val = int(settings_store.get("FIXER_SCHEDULER_INTERVAL"))
    except ValueError:
        val = 0
    return val if val > 0 else int(DEFAULTS["FIXER_SCHEDULER_INTERVAL"])


def _loop() -> None:
    started = False
    while not _stop.is_set():
        try:
            if enabled():
                if not started:
                    _start_workers()
                    started = True
                tick()
        except Exception as e:  # noqa: BLE001 - the loop must survive
            log.warning("scheduler tick failed: %s", type(e).__name__)
        _stop.wait(interval())


def _start_workers() -> None:
    _start_fallback()
    _start_github_sync()
    flow.start_refresher(_stop)


FALLBACK_INTERVAL = 60  # seconds. The 10-minute Hermes timeout must not wait for a slow scheduler tick.
_fallback_thread: threading.Thread | None = None


def _fallback_loop() -> None:
    while not _stop.wait(FALLBACK_INTERVAL):
        if not enabled():
            continue
        question_route.fallback_pass()
        question_route.muse_fallback_pass()
        lucy_webhook.miu_timeout_pass()


def _start_fallback() -> None:
    global _fallback_thread
    if not question_route.first_responder_on() or (_fallback_thread and _fallback_thread.is_alive()):
        return
    _fallback_thread = threading.Thread(target=_fallback_loop, name="hermes-fallback", daemon=True)
    _fallback_thread.start()


GITHUB_SYNC_INTERVAL = 600  # seconds. GitHub calls for /repos run here, never in a web request.
_github_thread: threading.Thread | None = None


def _github_loop() -> None:
    while not _stop.is_set():
        try:
            if enabled():
                automerge.refresh_github()
        except Exception as e:  # noqa: BLE001 - the loop must survive
            log.warning("github refresh failed: %s", type(e).__name__)
        _stop.wait(GITHUB_SYNC_INTERVAL)


def _start_github_sync() -> None:
    global _github_thread
    if _github_thread and _github_thread.is_alive():
        return
    _github_thread = threading.Thread(target=_github_loop, name="github-sync", daemon=True)
    _github_thread.start()


def start(settings: Settings) -> bool:
    """Start the scheduler thread. It always runs; each tick does nothing while FIXER_ENABLED is off.

    FIXER_ENABLED and FIXER_SCHEDULER_INTERVAL are read on every tick, not from `settings`.
    """
    global _thread
    if _thread and _thread.is_alive():
        return True
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="scheduler", daemon=True)
    _thread.start()
    log.info("scheduler thread started enabled=%s interval=%ss", enabled(), interval())
    return True


def stop() -> None:
    global _thread, _fallback_thread, _github_thread
    _stop.set()
    _fallback_thread = None
    _github_thread = None
    if _thread:
        _thread.join(timeout=5)
    _thread = None
