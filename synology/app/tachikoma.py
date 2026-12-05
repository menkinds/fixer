"""Tachikoma: the dispatcher inside FIXER. It hands eligible tasks to coding bots.

FIXER_DISPATCH=0 (default): Tachikoma never calls a hook. It only records a shadow note.
FIXER_DISPATCH=1: Tachikoma sends eligible personal tasks to Lara through the claude-hook runner.
Company tasks go to a stub. Add a Motoko adapter in `send_company`.
"""

import json
import os
import re
import threading
import urllib.request

from . import db, spec_prompt, telegram
from .config import SECRET_KEYS, load_settings
from .logging_setup import get_logger

log = get_logger("fixer.tachikoma")

DEFAULT_HOOK_URL = "https://claude-hook.effortlesslab.com/hooks/run"
TICK_SECONDS = 15.0
HOOK_TIMEOUT = 20.0
USER_AGENT = "fixer-tachikoma/0.3"

_pass_lock = threading.Lock()
_wake = threading.Event()
_stop = threading.Event()
_thread: threading.Thread | None = None


def _scrub(text: str) -> str:
    """Remove secret values from text that leaves the process."""
    for key in SECRET_KEYS:
        val = os.environ.get(key, "")
        if val:
            text = text.replace(val, "***")
    return text


def build_prompt(task: dict) -> str:
    """Final spec for one send: the task prompt or a filled template, always with the Save section."""
    text = spec_prompt.build_spec(task, task.get("base") or spec_prompt.DEFAULT_BASE)
    return spec_prompt.ensure_save_section(_scrub(text))


def _post_hook(url: str, secret: str, payload: dict) -> str | None:
    """POST the job. Return the job id (or None). Raise on any failure."""
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {secret}",
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=HOOK_TIMEOUT) as resp:  # noqa: S310 - URL comes from .env
        raw = resp.read(65536)
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return None
    if isinstance(data, dict):
        for key in ("job_id", "jobId", "id"):
            if isinstance(data.get(key), (str, int)) and str(data[key]):
                return str(data[key])
    return None


_CODE_RE = re.compile(r"error code:?\s*(\d{3,5})", re.I)


def _failure_note(e: Exception) -> str:
    """Short note for dispatch_note. Has the HTTP status and a short error code. No secret, no long body."""
    note = f"hook call failed: {type(e).__name__}"
    code = getattr(e, "code", None)
    if isinstance(code, int):
        note += f" {code}"
        try:
            body = e.read(8192).decode("utf-8", "replace")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            body = ""
        m = _CODE_RE.search(body)
        if m:
            note += f" (error code {m.group(1)})"
        else:
            try:
                data = json.loads(body)
                err = data.get("error") if isinstance(data, dict) else None
                if isinstance(err, (str, int)) and len(str(err)) <= 40 and "<" not in str(err):
                    note += f" ({err})"
            except ValueError:
                pass
    return _scrub(note)


def send_personal(task: dict) -> bool:
    """Send one personal task to Lara. Never sends twice. Return True when a job was sent."""
    task_id = task["id"]
    if not task["repo"]:
        db.set_dispatch(task_id, "blocked", "repo is missing")
        log.warning("task %s blocked: repo is missing", task_id)
        return False
    secret = os.environ.get("FIXER_HOOK_SECRET", "")
    if not secret:
        log.warning("hook not called: FIXER_HOOK_SECRET is empty")
        return False
    url = os.environ.get("FIXER_HOOK_URL", "") or DEFAULT_HOOK_URL
    prev = task["status"]
    try:
        claimed = db.claim_task(task_id, "lara", sending=True)
    except db.TaskError as e:
        log.info("task %s not sent: %s", task_id, e.message)
        return False
    try:
        prompt = build_prompt(claimed)
        db.set_sent_prompt(task_id, prompt)
    except Exception as e:  # noqa: BLE001 - a spec error must not reach the tick loop
        after = db.release_failed_send(task_id, prev, _failure_note(e))
        log.warning("task %s spec build failed (%s)", task_id, type(e).__name__)
        if after["status"] == "escalated":
            telegram.alert_escalated(after)
        return False
    payload = {"repo": claimed["repo"], "prompt": prompt, "create_pr": True, "thread": task_id,
               "timeout_min": claimed["timeout_min"] or load_settings().hook_timeout_min,
               "base": claimed["base"] or spec_prompt.DEFAULT_BASE}
    try:
        job_id = _post_hook(url, secret, payload)
    except Exception as e:  # noqa: BLE001 - any failure frees the slot
        after = db.release_failed_send(task_id, prev, _failure_note(e))
        log.warning("task %s send failed (%s); retry_count=%s status=%s", task_id, type(e).__name__,
                    after["retry_count"], after["status"])
        if after["status"] == "escalated":
            telegram.alert_escalated(after)
        return False
    db.mark_sent(task_id, job_id)
    log.info("task %s sent to lara job_id=%s", task_id, job_id or "none")
    return True


def send_company(task: dict) -> None:
    """Stub. Motoko hook URL is not confirmed. Replace this body with a Motoko adapter later.

    It never calls a hook, never makes a job id, never sets status running.
    """
    db.set_dispatch(task["id"], "stubbed", "company dispatch is a stub")
    log.info("task %s company dispatch stubbed (no hook call)", task["id"])


def run_pass() -> int:
    """One pass over eligible tasks. Return how many tasks it touched."""
    settings = load_settings()
    dispatch = settings.dispatch
    touched = 0
    with _pass_lock:
        for lane, sender in (("personal", send_personal), ("company", send_company)):
            # Send at most (max_concurrent - running) tasks per pass in one lane.
            free = settings.max_concurrent - sum(1 for t in db.list_tasks(lane) if t["status"] == "running")
            for task in db.list_eligible(lane):  # each list reads one lane only
                if not dispatch:
                    if task["dispatch_status"] not in ("shadow", "waiting_limit"):
                        db.set_dispatch(task["id"], "shadow", "FIXER_DISPATCH=0: would send")
                        log.info("shadow: task %s would be sent (FIXER_DISPATCH=0)", task["id"])
                        touched += 1
                    continue
                if lane == "company":
                    if task["dispatch_status"] != "stubbed":
                        sender(task)
                        touched += 1
                    continue
                if task["repo"] and free <= 0:
                    continue
                if sender(task):
                    free -= 1
                touched += 1
    return touched


def kick() -> None:
    """Ask the tick loop to run a pass soon. Does nothing when the loop is not running."""
    _wake.set()


def _loop() -> None:
    while not _stop.is_set():
        _wake.wait(TICK_SECONDS)
        _wake.clear()
        if _stop.is_set():
            break
        try:
            run_pass()
        except Exception as e:  # noqa: BLE001 - the loop must survive
            log.warning("tachikoma pass failed: %s", type(e).__name__)


def start() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="tachikoma", daemon=True)
    _thread.start()
    log.info("tachikoma started")


def stop() -> None:
    global _thread
    _stop.set()
    _wake.set()
    if _thread:
        _thread.join(timeout=5)
    _thread = None
