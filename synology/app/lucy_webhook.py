"""Job-end webhook to Lucy. One JSON POST per ended hook job.

Off unless FIXER_LUCY_WEBHOOK_URL and FIXER_LUCY_WEBHOOK_SECRET are both set.
Never raises. Never logs the URL, the secret, or the header: only the exception type.
"""

import json
import os
import urllib.error
import urllib.request

from . import db
from .logging_setup import get_logger

log = get_logger("fixer.lucy_webhook")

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
        req = urllib.request.Request(
            url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {secret}",
                     "User-Agent": USER_AGENT})
        opener = urllib.request.build_opener(_NoRedirect)
        with opener.open(req, timeout=TIMEOUT) as resp:  # noqa: S310 - URL comes from .env
            resp.read(1024)
            return 200 <= resp.status < 300
    except Exception as e:  # noqa: BLE001 - the scheduler must never see this
        try:
            log.warning("lucy webhook failed: %s", type(e).__name__)
        except Exception:  # noqa: BLE001
            pass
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
        return _post(body, secret, url)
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
        return _post(body, secret, url)
    except Exception as e:  # noqa: BLE001
        _warn(e)
        return False
