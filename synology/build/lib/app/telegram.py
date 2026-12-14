"""Telegram outbound alerts. Send only. No webhook, no polling, no route.

The channel is on only when FIXER_TELEGRAM_BOT_TOKEN and FIXER_TELEGRAM_CHAT_ID are both non-empty.
When it is off, every function here does nothing and opens no connection.
Never log the token or the chat id. Log the exception type only.
"""

import json
import os
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from . import db
from .logging_setup import get_logger

log = get_logger("fixer.telegram")

API_BASE = "https://api.telegram.org"
TIMEOUT = 10.0
SEOUL = ZoneInfo("Asia/Seoul")

# Results of send().
DISABLED, SENT, DUPLICATE, FAILED = "disabled", "sent", "duplicate", "failed"


def _creds() -> tuple[str, str] | None:
    token = os.environ.get("FIXER_TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("FIXER_TELEGRAM_CHAT_ID", "").strip()
    return (token, chat) if token and chat else None


def enabled() -> bool:
    return _creds() is not None


def seoul_today() -> str:
    return datetime.now(SEOUL).date().isoformat()


def _already_sent(key: str, day: str) -> bool:
    conn = db.connect()
    try:
        row = conn.execute("SELECT day FROM telegram_alerts WHERE alert_key = ?", (key,)).fetchone()
    finally:
        conn.close()
    return row is not None and row["day"] == day


def _record(key: str, day: str) -> None:
    with db.immediate() as conn:
        conn.execute(
            "INSERT INTO telegram_alerts (alert_key, day, sent_at) VALUES (?, ?, ?)"
            " ON CONFLICT(alert_key) DO UPDATE SET day = excluded.day, sent_at = excluded.sent_at",
            (key, day, db._now()))


def send(text: str, alert_key: str | None = None, *, api_base: str | None = None) -> str:
    """Send one message. Return disabled, sent, duplicate, or failed. Never raise.

    With alert_key, send at most once per key per Asia/Seoul calendar day.
    """
    creds = _creds()
    if creds is None:
        return DISABLED
    token, chat = creds
    try:
        day = seoul_today()
        if alert_key and _already_sent(alert_key, day):
            return DUPLICATE
        body = json.dumps({"chat_id": chat, "text": text[:4000], "disable_web_page_preview": True}).encode()
        req = urllib.request.Request(
            f"{(api_base or API_BASE).rstrip('/')}/bot{token}/sendMessage", data=body, method="POST",
            headers={"Content-Type": "application/json", "User-Agent": "fixer-telegram/0.1"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310 - fixed https base
            resp.read(65536)
        if alert_key:
            _record(alert_key, day)
        return SENT
    except Exception as e:  # noqa: BLE001 - an alert must never break the caller
        log.warning("telegram send failed: %s", type(e).__name__)
        return FAILED


def alert_escalated(task: dict) -> str:
    """One short alert when a task becomes escalated. Dedup key escalated:{task_id}."""
    if not enabled():
        return DISABLED
    from .tachikoma import _scrub  # late import: tachikoma imports this module

    note = _scrub(" ".join((task.get("dispatch_note") or "").split()))[:120]
    title = _scrub(" ".join((task.get("title") or "").split()))[:80]
    text = f"FIXER escalated [{task['lane']}] {title} ({task['id']})"
    if note:
        text += f"\n{note}"
    return send(text, f"escalated:{task['id']}")
