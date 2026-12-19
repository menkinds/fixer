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

from . import attachments, automerge, db, settings_store, spec_prompt, telegram
from .config import SECRET_KEYS, load_settings
from .logging_setup import get_logger

log = get_logger("fixer.tachikoma")

DEFAULT_HOOK_URL = "https://claude-hook.effortlesslab.com/hooks/run"
TICK_SECONDS = 15.0
HOOK_TIMEOUT = 20.0
USER_AGENT = "fixer-tachikoma/0.3"
PROMPT_MAX_CHARS = 20_000  # claude-runner rejects a longer prompt with 400 (MAX_PROMPT); over it, images go as links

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
    # Sign the image URLs at every send. Add the section after the scrub (a signed URL holds no env secret).
    return attachments.refresh_prompt(spec_prompt.finalize(_scrub(text)), task["id"])


def _post_hook_data(url: str, secret: str, payload: dict) -> dict:
    """POST the job. Return the JSON reply (empty dict when it is not JSON). Raise on any failure."""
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
        return {}
    return data if isinstance(data, dict) else {}


def _job_id_of(data: dict) -> str | None:
    for key in ("job_id", "jobId", "id"):
        if isinstance(data.get(key), (str, int)) and str(data[key]):
            return str(data[key])
    return None


def _post_hook(url: str, secret: str, payload: dict) -> str | None:
    """POST the job. Return the job id (or None). Raise on any failure."""
    return _job_id_of(_post_hook_data(url, secret, payload))


_CODE_RE = re.compile(r"error code:?\s*(\d{3,5})", re.I)


_URL_RE = re.compile(r"https?://\S+")


def _outgoing_prompt(prompt: str, task_id: str) -> str:
    """The prompt for the hook: images inline when the whole thing stays small, else as links."""
    full = attachments.refresh_prompt(prompt, task_id, inline=True)
    if len(full) <= PROMPT_MAX_CHARS:
        return full
    log.info("task %s prompt too big for inline images (%s bytes); sending links", task_id, len(full.encode()))
    return attachments.refresh_prompt(prompt, task_id)


def _is_client_error(e: Exception) -> bool:
    """A 4xx from the hook (not 408/429). Sending the same request again cannot work."""
    code = getattr(e, "code", None)
    return isinstance(code, int) and 400 <= code < 500 and code not in (408, 429)


def _failure_note(e: Exception, size: int | None = None) -> str:
    """Short note for dispatch_note. Has the HTTP status, a short error code, the request size.

    No secret, no signed URL, no long body.
    """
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
                err = (data.get("error") or data.get("detail")) if isinstance(data, dict) else None  # runner: detail
                if isinstance(err, (str, int)) and len(str(err)) <= 80 and "<" not in str(err):
                    note += f" ({err})"
            except ValueError:
                text = " ".join(_URL_RE.sub("", body).split())
                if text and "<" not in text and len(text) <= 80:
                    note += f" ({text})"
    if size is not None:
        note += f" [request {size} bytes]"
    return _scrub(note)


def send_personal(task: dict) -> bool:
    """Send one personal task to Lara. Never sends twice. Return True when a job was sent."""
    task_id = task["id"]
    if not db.is_eligible(task):
        log.info("task %s not sent: not eligible", task_id)
        return False
    if not task["repo"]:
        db.set_dispatch(task_id, "blocked", "repo is missing")
        log.warning("task %s blocked: repo is missing", task_id)
        return False
    secret = os.environ.get("FIXER_HOOK_SECRET", "")
    if not secret:
        log.warning("hook not called: FIXER_HOOK_SECRET is empty")
        return False
    url = settings_store.get("FIXER_HOOK_URL") or DEFAULT_HOOK_URL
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
    # The stored prompt keeps URLs only. The sent prompt carries the image bytes (base64).
    payload = {"repo": claimed["repo"], "prompt": _outgoing_prompt(prompt, task_id),
               "create_pr": True, "thread": task_id,
               "timeout_min": claimed["timeout_min"] or load_settings().hook_timeout_min,
               "base": claimed["base"] or spec_prompt.DEFAULT_BASE}
    if _pushes_to_pr_branch(claimed):
        # It fixes PR N on N's own claude/ branch: the runner pushes there and opens no PR of its own.
        # A separate fix PR never reaches PR N until someone merges it, so N's CI stays red.
        payload.update(branch=claimed["base"], create_pr=False)
    if db.extra_repo_list(claimed):
        payload["extra_repos"] = db.extra_repo_list(claimed)
    try:
        job_id = _post_hook(url, secret, payload)
    except Exception as e:  # noqa: BLE001 - any failure frees the slot
        final = _is_client_error(e)
        after = db.release_failed_send(task_id, prev, _failure_note(e, len(json.dumps(payload).encode())), final)
        log.warning("task %s send failed (%s%s); retry_count=%s status=%s", task_id, type(e).__name__,
                    " 4xx, no retry" if final else "", after["retry_count"], after["status"])
        _dispatch_event(claimed, "dispatch_failed", "fail", "라라에게 보내지 못함: " + (after.get("dispatch_note") or type(e).__name__))
        if after["status"] == "escalated":
            telegram.alert_escalated(after)
        return False
    db.mark_sent(task_id, job_id)
    _dispatch_event(claimed, "dispatched", "info", f"라라에게 보냄 · 러너 작업 {job_id or '번호 없음'}", job_id)
    log.info("task %s sent to lara job_id=%s", task_id, job_id or "none")
    return True


def _pushes_to_pr_branch(task: dict) -> bool:
    return bool(task.get("fix_pr")) and (task.get("base") or "").startswith("claude/") and not db.extra_repo_list(task)


def _dispatch_event(task: dict, kind: str, result: str, note: str, job_id: str | None = None) -> None:
    """One 문서함 line per send, so a task shows whether the runner took it (and with which job id)."""
    from . import events

    if task.get("priority") == "top":
        note = "[최우선] " + note  # text mark: the owner can see a top task in the 문서함
    events.record(kind, result, actor="tachikoma", task_id=task["id"], repo=task.get("repo"), note=note,
                  notify=False, tags=["dispatch", f"job:{job_id}"] if job_id else ["dispatch"])


def send_follow_up(question_id: str, answer: str) -> dict:
    """Answer one question and start a follow-up hook job on the same task and branch.

    A direct send for Lucy. It does not need FIXER_DISPATCH. It makes no new task and no new pull request.
    Raise db.TaskError when the send cannot start. The question stays open then.
    """
    secret = os.environ.get("FIXER_HOOK_SECRET", "")
    if not secret:
        raise db.TaskError("hook is not configured (FIXER_HOOK_SECRET is empty)", 503)
    url = settings_store.get("FIXER_HOOK_URL") or DEFAULT_HOOK_URL
    _, task = db.reserve_follow_up(question_id)
    task_id = task["id"]
    try:
        # This question counts as answered in the prompt. Older answered questions come first.
        past = db.answered_questions(task_id)
        current = db.get_question(question_id)
        branch = task["job_branch"]
        prompt = spec_prompt.build_follow_up(task, past + [{"text": current["text"], "answer": answer}],  # type: ignore[index]
                                             branch)
        prompt = attachments.refresh_prompt(_scrub(prompt), task_id)
        db.set_sent_prompt(task_id, prompt)
        payload = {"repo": task["repo"], "prompt": _outgoing_prompt(prompt, task_id),
                   "create_pr": True, "thread": task_id,
                   "timeout_min": task["timeout_min"] or load_settings().hook_timeout_min,
                   "base": branch or task["base"] or spec_prompt.DEFAULT_BASE}
        if db.extra_repo_list(task):
            payload["extra_repos"] = db.extra_repo_list(task)
        data = _post_hook_data(url, secret, payload)
    except Exception as e:  # noqa: BLE001 - any failure frees the slot and keeps the question open
        db.abort_follow_up(task_id, _failure_note(e))
        log.warning("task %s follow-up failed (%s)", task_id, type(e).__name__)
        raise db.TaskError("follow-up send failed; the question is still open", 502)
    job_id = _job_id_of(data)
    new_branch = data.get("branch") if isinstance(data.get("branch"), str) and db._BASE.match(data["branch"]) else None
    db.mark_sent(task_id, job_id)
    db.finish_follow_up(question_id, answer, job_id, new_branch)
    _dispatch_event(task, "dispatched", "info", f"답을 받아 라라에게 이어서 보냄 · 러너 작업 {job_id or '번호 없음'}", job_id)
    log.info("task %s follow-up sent job_id=%s", task_id, job_id or "none")
    return db.get_task(task_id)  # type: ignore[return-value]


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
                if automerge.drop_stale_conflict(task):  # its PR landed or closed while it waited
                    touched += 1
                    continue
                wait = automerge.repo_blocker(task)  # one job per repo at a time
                if wait:
                    db.set_dispatch(task["id"], "waiting_repo", wait)
                    continue
                automerge.supersede_chain(task)  # older fix PRs of the same fix_pr are replaced by this task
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
