"""Webhook to Lucy: one JSON POST per real event that needs her action.

Every event has a stable event_id and is stored in `lucy_events` before it is sent, so the same event_id is never
sent twice (also after a restart). Lucy claims an event with the MCP tool `claim_event`. An event nobody claimed is
sent again with the same event_id (`resend_pass`), at most RESEND_MAX times.

Off unless FIXER_LUCY_WEBHOOK_URL and FIXER_LUCY_WEBHOOK_SECRET are both set.
Never raises. Never logs the URL, the secret, or the header: only the exception type.
"""

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from . import db
from .logging_setup import get_logger

log = get_logger("fixer.lucy_webhook")

# ---- which events wake Lucy: the one place to read and change it -------------------------------
# kind -> does it wake her? A job end is decided by wakes_lucy() below (it depends on a PR and on a scheduled retry).
WAKE_KINDS = {
    "job_ended": None,        # see wakes_lucy
    "question_asked": True,   # from ask_lucy or a Lara `## 질문` item (not a FIXER-made question)
    "owner_answered": True,
    "job_retry": False,       # the task goes to Lara again: nothing for Lucy to do
    "job_sent": False,
    "status_change": False,
}
RESEND_MAX = 2  # extra sends of an unclaimed event, after the first one
RESEND_DEFAULT_MIN = 30


def wakes_lucy(kind: str, *, has_pr: bool = False, retry_scheduled: bool = False) -> bool:
    """True when this event must wake Lucy. Others only get a Telegram line and a 문서함 entry.

    job_ended wakes her when the job has a PR, or when it has none and no retry is scheduled
    (a done job without PR, a failed job whose automatic retry is used up, an escalated task).
    """
    if kind == "job_ended":
        return bool(has_pr) or not retry_scheduled
    return bool(WAKE_KINDS.get(kind, False))


def resend_min() -> int:
    """Minutes before an unclaimed event is sent again. 0 turns the resend off. Default 30."""
    try:
        return max(0, int(os.environ.get("FIXER_LUCY_RESEND_MIN") or RESEND_DEFAULT_MIN))
    except ValueError:
        return RESEND_DEFAULT_MIN


TIMEOUT = 5.0
SUMMARY_MAX = 1500
USER_AGENT = "fixer-webhook/0.1"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):  # never forward the bearer header to another place
        return None


def config() -> tuple[str, str] | None:
    """Return (url, secret) when the webhook is on, else None. One warning when only one value is set."""
    url = os.environ.get("FIXER_LUCY_WEBHOOK_URL", "").strip()
    secret = os.environ.get("FIXER_LUCY_WEBHOOK_SECRET", "").strip()
    if url and secret:
        return url, secret
    if url or secret:
        log.warning("lucy webhook is off: set both FIXER_LUCY_WEBHOOK_URL and FIXER_LUCY_WEBHOOK_SECRET")
    return None


def _clean(text: str, secret: str) -> str:
    from . import tachikoma

    text = tachikoma._scrub(text)
    return text.replace(secret, "***")[:SUMMARY_MAX]


def job_event_id(task_id: str, job_id: str, event_type: str) -> str:
    return f"job_ended:{task_id}:{job_id}:{event_type}"


def _send_new(event_id: str, kind: str, body: dict, secret: str, url: str, task_id=None, job_id=None) -> bool:
    """Store the event, then send it. A known event_id is never sent here again."""
    body["event_id"] = event_id
    if not db.register_lucy_event(event_id, kind, task_id, job_id, json.dumps(body, ensure_ascii=False)):
        return False
    return _post(body, secret, url)


def notify(task: dict, job_id: str, summary: str, event_type: str = "needs_review", rules: list[str] | None = None,
           detail: str | None = None) -> bool:
    """Post the job-end event once. Return True when the POST got a 2xx answer. Never raise."""
    try:
        cfg = config()
        if cfg is None or not job_id:
            return False
        url, secret = cfg
        if not db.claim_webhook(job_id):
            return False  # already sent for this job
        body = {
            "event": "job_ended", "task_id": task["id"], "title": task["title"], "lane": task["lane"],
            "event_type": event_type, "rules_failed": rules or [], "detail": _clean(detail or "", secret) or None,
            "job_id": job_id, "status": task["status"], "pr_url": task.get("pr_url") or None,
            "summary": _clean(summary or "", secret),
            "questions": db.job_questions(task["id"], job_id),
        }
        return _send_new(job_event_id(task["id"], job_id, event_type), "job_ended", body, secret, url,
                         task["id"], job_id)
    except Exception as e:  # noqa: BLE001 - the scheduler must never see this
        _warn(e)
        return False


def _post(body: dict, secret: str, url: str) -> bool:
    req = urllib.request.Request(
        url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {secret}",
                 "User-Agent": USER_AGENT})
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(req, timeout=TIMEOUT) as resp:  # noqa: S310 - URL comes from .env
        resp.read(1024)
        return 200 <= resp.status < 300


def _warn(e: Exception) -> None:
    try:
        log.warning("lucy webhook failed: %s", type(e).__name__)
    except Exception:  # noqa: BLE001
        pass


def notify_owner_answered(question: dict) -> bool:
    """Post one owner_answered event to the Lucy webhook. Return True on a 2xx answer. Never raise."""
    try:
        cfg = config()
        if cfg is None:
            return False
        url, secret = cfg
        body = {
            "event": "owner_answered", "question_id": question["id"], "title": question["title"],
            "task_id": question.get("task_id"), "repo": question.get("repo"), "pr": question.get("pr"),
            "answer": _clean(question.get("answer") or "", secret), "answered_at": question.get("answered_at"),
        }
        if question.get("kind") == "task":  # an owner-only task, not an owner question: id is the task id
            body["owner_task"] = True
        return _send_new(f"owner_answered:{question['id']}", "owner_answered", body, secret, url,
                         question.get("task_id"))
    except Exception as e:  # noqa: BLE001
        _warn(e)
        return False


def notify_question_asked(question: dict) -> bool:
    """Post one question_asked event (a new question for Lucy). Same signing as the other events. Never raise."""
    try:
        cfg = config()
        if cfg is None:
            return False
        url, secret = cfg
        body = {"event": "question_asked", "question_id": question["id"], "agent": question.get("agent"),
                "lane": question.get("lane"), "task_id": question.get("task_id")}
        return _send_new(f"question_asked:{question['id']}", "question_asked", body, secret, url,
                         question.get("task_id"))
    except Exception as e:  # noqa: BLE001
        _warn(e)
        return False


def _still_needed(row: dict) -> bool:
    """False when Lucy has nothing left to do for this event (so it is not sent again)."""
    from . import automerge

    try:
        if row["kind"] == "question_asked":
            q = db.get_question(row["event_id"].split(":", 1)[1])
            return bool(q) and q["status"] == "open"
        if row["kind"] == "job_ended" and row["task_id"]:
            task = db.get_task(row["task_id"])
            if task is None or task["status"] in ("closed", "archived"):
                return False
            pipe = automerge.get_row(row["task_id"])
            return not (pipe and pipe.get("pr_state") in ("merged", "closed"))
    except Exception as e:  # noqa: BLE001
        _warn(e)
    return True


def resend_pass(now: datetime | None = None) -> int:
    """Send each unclaimed event again (same event_id) after FIXER_LUCY_RESEND_MIN minutes, at most RESEND_MAX
    times. No new question or event is made. Return how many were sent. Never raise."""
    sent = 0
    try:
        minutes, cfg = resend_min(), config()
        if not minutes or cfg is None:
            return 0
        url, secret = cfg
        now = now or datetime.now(timezone.utc)
        cutoff = (now - timedelta(minutes=minutes)).isoformat(timespec="seconds")
        for row in db.due_lucy_events(cutoff, RESEND_MAX):
            if not _still_needed(row):
                db.stop_lucy_event(row["event_id"])
                continue
            n = db.mark_lucy_resend(row["event_id"], cutoff, RESEND_MAX, now.isoformat(timespec="seconds"))  # one winner; 0 = not due any more
            if not n:
                continue
            body = json.loads(row["payload"])
            body["resend"] = n - 1
            try:
                if _post(body, secret, url):
                    sent += 1
            except Exception as e:  # noqa: BLE001 - the next resend (if any) tries again
                _warn(e)
            from . import events

            events.record("other", "info", actor="tachikoma", task_id=row["task_id"], notify=False,
                          note=f"루시가 아직 맡지 않아 같은 이벤트를 다시 보냄 ({n - 1}/{RESEND_MAX}) · {row['event_id']}"[:300])
    except Exception as e:  # noqa: BLE001
        _warn(e)
    return sent
