"""Route a new question (question_asked) to Hermes first, then to Lucy.

On when FIXER_QUESTION_ROUTE=hermes and both FIXER_HERMES_WEBHOOK_URL and FIXER_HERMES_WEBHOOK_SECRET are set.
Only personal-lane questions go to Hermes. Company questions go straight to Lucy.
If Hermes does not answer or escalate within FIXER_HERMES_TIMEOUT_MIN minutes (default 10), fallback_pass()
sends the event to Lucy. The job_ended event is not routed here: it always goes to Lucy.
Never logs the URL or the secret.
"""

import hashlib
import hmac
import json
import os
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from . import db, lucy_webhook
from .logging_setup import get_logger

log = get_logger("fixer.question_route")

HERMES_LANE = "personal"


def hermes_config() -> tuple[str, str] | None:
    """Return (url, secret) when Hermes-first routing is on, else None."""
    if os.environ.get("FIXER_QUESTION_ROUTE", "lucy").strip() != "hermes":
        return None
    url = os.environ.get("FIXER_HERMES_WEBHOOK_URL", "").strip()
    secret = os.environ.get("FIXER_HERMES_WEBHOOK_SECRET", "").strip()
    if url and secret:
        return url, secret
    log.warning("hermes routing is off: set both FIXER_HERMES_WEBHOOK_URL and FIXER_HERMES_WEBHOOK_SECRET")
    return None


def timeout_min() -> int:
    try:
        return max(1, int(os.environ.get("FIXER_HERMES_TIMEOUT_MIN") or 10))
    except ValueError:
        return 10


def sign(secret: str, timestamp: str, body: bytes) -> str:
    """Hermes `generic` scheme: HMAC-SHA256 hex of `<timestamp>.<body>` (header X-Webhook-Signature-V2)."""
    return hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def _post_hermes(question: dict, url: str, secret: str) -> bool:
    title = lucy_webhook._clean(question.get("title") or question.get("text") or "", secret)
    body = json.dumps({"event": "question_asked", "question_id": question["id"], "title": title,
                       "agent": question.get("agent"), "lane": question.get("lane"),
                       "task_id": question.get("task_id")}, ensure_ascii=False).encode("utf-8")
    ts = str(int(time.time()))
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/json", "X-Webhook-Timestamp": ts,
                 "X-Webhook-Signature-V2": sign(secret, ts, body), "User-Agent": lucy_webhook.USER_AGENT})
    opener = urllib.request.build_opener(lucy_webhook._NoRedirect)
    with opener.open(req, timeout=lucy_webhook.TIMEOUT) as resp:  # noqa: S310 - URL comes from .env
        resp.read(1024)
        return 200 <= resp.status < 300


def notify_asked(question: dict) -> None:
    """Send question_asked to Hermes when routing is on, else (or when Hermes fails) to Lucy. Never raise."""
    try:
        cfg = hermes_config()
        if cfg and question.get("lane") == HERMES_LANE and question.get("status", "open") == "open":
            try:
                if _post_hermes(question, *cfg) and db.mark_sent_to_hermes(question["id"]):
                    return
            except Exception as e:  # noqa: BLE001 - fall through to Lucy
                log.warning("hermes webhook failed: %s", type(e).__name__)
        lucy_webhook.notify_question_asked(question)
    except Exception as e:  # noqa: BLE001 - the caller must never see this
        try:
            log.warning("question routing failed: %s", type(e).__name__)
        except Exception:  # noqa: BLE001
            pass


def escalate(question_id: str, note: str | None) -> dict:
    """Hermes gives the question to Lucy. Fire the Lucy webhook. Raise db.TaskError when it cannot move."""
    q = db.get_question(question_id)
    if q is None:
        raise db.TaskError("question not found", 404)
    if q["status"] != "open":
        raise db.TaskError("question is not open", 409)
    if q["route_to"] == "lucy":
        raise db.TaskError("question is already with Lucy", 409)
    if q["route_to"] is None:  # it never went through Hermes (routing was off): claim it so only one path sends
        db.mark_sent_to_hermes(question_id)
    moved = db.hand_to_lucy(question_id, note)
    if moved is None:
        raise db.TaskError("question is already with Lucy", 409)
    lucy_webhook.notify_question_asked(moved)
    return moved


def fallback_pass(now: datetime | None = None) -> int:
    """Send every question that waited for Hermes longer than the timeout to Lucy. Return how many. Never raise."""
    sent = 0
    try:
        now = now or datetime.now(timezone.utc)
        cutoff = (now - timedelta(minutes=timeout_min())).isoformat(timespec="seconds")
        for qid in db.hermes_timed_out(cutoff):
            q = db.hand_to_lucy(qid)  # one winner: Hermes may have escalated at the same time
            if q is not None:
                lucy_webhook.notify_question_asked(q)
                sent += 1
    except Exception as e:  # noqa: BLE001
        try:
            log.warning("hermes fallback failed: %s", type(e).__name__)
        except Exception:  # noqa: BLE001
            pass
    return sent
