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

from . import db, settings_store
from .logging_setup import get_logger

log = get_logger("fixer.lucy_webhook")

# ---- which events wake Lucy: the one place to read and change it -------------------------------
# kind -> does it wake her? A job end is decided by wakes_lucy() below (it depends on a PR and on a scheduled retry).
WAKE_KINDS = {
    "job_ended": None,        # see wakes_lucy
    "question_asked": True,   # from ask_lucy or a Lara `## 질문` item (not a FIXER-made question)
    "owner_answered": True,
    "chat_mentioned": True,   # lucy was mentioned or replied to in a chatroom thread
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
        return max(0, int(settings_store.get("FIXER_LUCY_RESEND_MIN") or RESEND_DEFAULT_MIN))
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
    url = settings_store.get("FIXER_LUCY_WEBHOOK_URL").strip()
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


def miu_first_on() -> bool:
    """FIXER_MIU_FIRST_EVENTS=1 and Miu (Muse) is set up. Anything else keeps every event going to Lucy."""
    if settings_store.get("FIXER_MIU_FIRST_EVENTS").strip() != "1":
        return False
    from . import question_route

    return question_route.muse_set_up()


def _miu_first(lane, task_id, direct: bool) -> bool:
    """True when this event goes to Miu first: switch on, personal lane (an unknown lane = the task is personal)."""
    if direct or not miu_first_on():
        return False
    if lane is None and task_id:
        task = db.get_task(task_id)
        lane = task["lane"] if task else None
    return lane == "personal"


def _send_new(event_id: str, kind: str, body: dict, secret: str, url: str, task_id=None, job_id=None,
              lane=None, direct: bool = False) -> bool:
    """Store the event, then send it. A known event_id is never sent here again.
    With the Miu-first switch on, a personal event is sent to Miu instead of Lucy."""
    body["event_id"] = event_id
    miu = _miu_first(lane, task_id, direct)
    if not db.register_lucy_event(event_id, kind, task_id, job_id, json.dumps(body, ensure_ascii=False),
                                  "muse" if miu else None):
        return False
    if miu:
        return _send_to_miu(event_id, body)
    return _post(body, secret, url)


MUSE_TRIES = 2


def _send_to_miu(event_id: str, body: dict) -> bool:
    """POST to the Muse webhook (two tries). No Muse webhook: Miu polls list_pending_events, nothing is sent.
    A failed POST sends the event to Lucy at once."""
    from . import question_route

    cfg = question_route.muse_webhook_config()
    if cfg is None:
        return True
    url, secret = cfg
    out = {**body, "first": "muse"}
    for _ in range(MUSE_TRIES):
        try:
            if _post(out, secret, url):
                return True
        except Exception as e:  # noqa: BLE001
            _warn(e)
    _to_lucy(event_id, "tachikoma", "Miu 웹훅 전달 실패", "미우 웹훅 실패: 루시에게 바로 보냄")
    return False


def _to_lucy(event_id: str, by: str, note: str | None, log_text: str) -> bool:
    """Mark a Miu-stage event as escalated and send it (same event_id) to Lucy once. One 문서함 entry."""
    moved, row = db.escalate_lucy_event(event_id, by, note)
    if not moved or row is None:
        return False
    from . import events

    events.record("other", "info", actor="tachikoma", task_id=row["task_id"], notify=False,
                  note=f"{log_text} · {event_id}"[:300])
    return _post_escalated(row, note)


def _post_escalated(row: dict, note: str | None) -> bool:
    """Send the stored payload of an escalated event to the Lucy webhook, same event_id."""
    cfg = config()
    if cfg is None:
        return False
    body = json.loads(row["payload"])
    body["escalated_from"] = "miu"
    if note:
        body["escalate_note"] = note
    try:
        return _post(body, cfg[1], cfg[0])
    except Exception as e:  # noqa: BLE001 - resend_pass sends it again
        _warn(e)
        return False


def escalate_event(event_id: str, by: str, note: str) -> bool:
    """Miu gives an event to Lucy. Raise db.TaskError (404/409) when it cannot move. True = Lucy webhook got it."""
    moved, row = db.escalate_lucy_event(event_id, by, note)
    if row is None:
        raise db.TaskError("event not found", 404)
    if not moved:
        if row.get("first_to") != "muse":
            raise db.TaskError("event is not a Miu event", 409)
        if row.get("escalated_at"):
            raise db.TaskError("event was already escalated to Lucy", 409)
        raise db.TaskError(f"already claimed by {row['claimed_by']} at {row['claimed_at']}", 409)
    from . import events

    events.record("other", "info", actor=by, task_id=row["task_id"], notify=False,
                  note=f"미우가 루시에게 이벤트를 넘김 · {event_id} - 이유: {note}"[:300])
    return _post_escalated(row, note)


def miu_timeout_pass(now: datetime | None = None) -> int:
    """A Miu-stage event nobody claimed within FIXER_MUSE_ANSWER_TIMEOUT_MIN minutes goes to Lucy, once. Never raise."""
    sent = 0
    try:
        from . import question_route

        mins = question_route.muse_timeout_min()
        now = now or datetime.now(timezone.utc)
        cutoff = (now - timedelta(minutes=mins)).isoformat(timespec="seconds")
        for row in db.muse_stage_timed_out(cutoff):
            if not _still_needed(row):
                db.stop_lucy_event(row["event_id"])
                continue
            if _to_lucy(row["event_id"], "tachikoma", f"{mins}분 안에 미우가 맡지 않음",
                        f"미우가 {mins}분 안에 맡지 않아 루시에게 보냄"):
                sent += 1
    except Exception as e:  # noqa: BLE001
        _warn(e)
    return sent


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
                         task["id"], job_id, lane=task.get("lane"))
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
                         question.get("task_id"), lane=question.get("lane"))
    except Exception as e:  # noqa: BLE001
        _warn(e)
        return False


def notify_question_asked(question: dict, direct: bool = False) -> bool:
    """Post one question_asked event (a new question for Lucy). Same signing as the other events. Never raise.
    direct=True: the question already passed the Muse level, so it goes to Lucy and never to Miu."""
    try:
        cfg = config()
        if cfg is None:
            return False
        url, secret = cfg
        body = {"event": "question_asked", "question_id": question["id"], "agent": question.get("agent"),
                "lane": question.get("lane"), "task_id": question.get("task_id")}
        return _send_new(f"question_asked:{question['id']}", "question_asked", body, secret, url,
                         question.get("task_id"), lane=question.get("lane"), direct=direct)
    except Exception as e:  # noqa: BLE001
        _warn(e)
        return False


def notify_chat_mentioned(thread_id: str, wake_id: int, message_id: int, reason: str | None) -> bool:
    """One chat_mentioned event per wake row (coalesced wakes send once). Direct to Lucy, never to Miu.
    The body holds ids and the scrubbed mention_reason only, never message text. Never raise."""
    try:
        cfg = config()
        if cfg is None:
            return False
        url, secret = cfg
        from . import chat

        body = {"event": "chat_mentioned", "thread_id": thread_id, "message_id": message_id,
                "mention_reason": _clean(reason or "", secret), "notice": chat.NOTICE}
        return _send_new(f"chat_mentioned:{thread_id}:{wake_id}", "chat_mentioned", body, secret, url,
                         lane="personal", direct=True)
    except Exception as e:  # noqa: BLE001
        _warn(e)
        return False


def notify_kiwi_answered(question: dict) -> bool:
    """Kiwi closed a question that Lucy asked it: one question_asked event (wakes Lucy), sent direct (never to Miu).
    The event id is unique for the answer. Never raise."""
    try:
        cfg = config()
        if cfg is None:
            return False
        url, secret = cfg
        body = {"event": "question_asked", "question_id": question["id"], "agent": "kiwi", "answered_by": "kiwi",
                "lane": question.get("lane"), "task_id": question.get("task_id")}
        return _send_new(f"question_answered:kiwi:{question['id']}", "question_asked", body, secret, url,
                         question.get("task_id"), lane=question.get("lane"), direct=True)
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
        if row["kind"] == "chat_mentioned":
            _, tid, wid = row["event_id"].split(":", 2)
            conn = db.connect()
            try:
                w = conn.execute("SELECT status FROM chat_wakes WHERE id = ? AND thread_id = ?", (wid, tid)).fetchone()
            finally:
                conn.close()
            return bool(w) and w[0] != "done"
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
