"""nas-runner API client. Runs a named deploy task (for example bot-update-fixer) and reads its result.

URL from FIXER_NAS_RUNNER_URL, bearer token from FIXER_NAS_RUNNER_TOKEN
(the same value as NAS_RUNNER_FIXER_TOKEN in nas-runner).
Real API (nas-runner, Bearer only). The API has no run id. The task name is the key:
  POST {URL}/api/fixer/run                -> {"started": true} or {"queued": true, "position": n}
                                             body {"name": "bot-update-xxx"}. 409 = already running or queued.
  GET  {URL}/api/fixer/result?name=<name> -> {"status": "never_run|running|finished",
                                             "exit_code": int|null, "finished_at": "YYYY-MM-DD HH:MM:SS"|null,
                                             "output_tail": "..."}
start() returns a run mark "<task name>|<UTC ISO time>". status() reads the task result
and counts a finish as this run only when finished_at is not before the mark time.
finished_at has no time zone in the log. It is NAS local time: read with FIXER_NAS_RUNNER_UTC_OFFSET
(default +09:00, Korea). The FIXER container itself runs in UTC, so its local time must not be used.
"""

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from . import settings_store

TIMEOUT = 20.0
USER_AGENT = "fixer-tachikoma/0.4"


class RunnerError(Exception):
    pass


def enabled() -> bool:
    return bool(settings_store.get("FIXER_NAS_RUNNER_URL").strip() and os.environ.get("FIXER_NAS_RUNNER_TOKEN", "").strip())


def _reason(e: urllib.error.HTTPError) -> str:
    """nas-runner's own reason for a refusal (its JSON reason/error), clipped. Never contains the token."""
    try:
        d = json.loads(e.read(4096) or b"{}")
    except Exception:  # noqa: BLE001
        return ""
    why = d.get("reason") or d.get("error") if isinstance(d, dict) else ""
    return f": {str(why)[:160]}" if why else ""


def _call(method: str, path: str, body: dict | None = None, ok_codes: tuple = ()) -> dict:
    base = settings_store.get("FIXER_NAS_RUNNER_URL").strip().rstrip("/")
    req = urllib.request.Request(
        base + path, method=method, data=json.dumps(body or {}).encode() if method == "POST" else None,
        headers={"Authorization": f"Bearer {os.environ.get('FIXER_NAS_RUNNER_TOKEN', '')}",
                 "Content-Type": "application/json", "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310 - URL comes from .env
            raw = resp.read(1 << 20)
    except urllib.error.HTTPError as e:
        if e.code in ok_codes:
            return {"http_status": e.code}
        raise RunnerError(f"nas-runner HTTP {e.code}" + _reason(e)) from None
    except Exception as e:  # noqa: BLE001
        raise RunnerError(f"nas-runner call failed: {type(e).__name__}") from None
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def start(task_name: str) -> str:
    """Start the deploy task. Return the run mark "<task name>|<UTC ISO time>".

    HTTP 409 (already running or queued) counts as started.
    """
    mark = f"{task_name}|{datetime.now(timezone.utc).isoformat()}"
    data = _call("POST", "/api/fixer/run", {"name": task_name}, ok_codes=(409,))
    if data.get("http_status") == 409 or data.get("started") or data.get("queued"):
        return mark
    raise RunnerError("nas-runner did not start the task")


def nas_tz() -> timezone:
    """The NAS time zone as a fixed offset ("+09:00"). A bad value falls back to +09:00."""
    m = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", settings_store.get("FIXER_NAS_RUNNER_UTC_OFFSET").strip() or "+09:00")
    if not m:
        return timezone(timedelta(hours=9))
    sign = -1 if m.group(1) == "-" else 1
    return timezone(sign * timedelta(hours=int(m.group(2)), minutes=int(m.group(3))))


def _parse_finished(text: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(text).strip().replace("T", " "))
    except ValueError:
        return None
    return dt.replace(tzinfo=nas_tz()) if dt.tzinfo is None else dt


def status(run: str) -> tuple[str, str]:
    """Return (state, note). state: running | done | failed."""
    name, sep, since = str(run).partition("|")
    started = None
    if sep:
        try:
            started = datetime.fromisoformat(since)
        except ValueError:
            started = None
        if started is not None and started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
    if not name or started is None:
        raise RunnerError("bad run mark")
    data = _call("GET", "/api/fixer/result?" + urllib.parse.urlencode({"name": name}))
    st = str(data.get("status") or "").lower()
    note = " ".join(str(data.get("output_tail") or "").split())[-300:]
    if st != "finished":
        return "running", note
    finished = _parse_finished(data.get("finished_at") or "")
    if finished is None or finished < started.replace(microsecond=0):
        return "running", note
    return ("done" if data.get("exit_code") == 0 else "failed"), note
