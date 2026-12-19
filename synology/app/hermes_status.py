"""Read-only Hermes status for the FIXER screen.

Hermes API server (port 8642 on the NAS loopback):
  GET /health        open, no key. Returns {"status","platform","version"}. Checked on the real NAS Hermes 0.23.6.
  GET /api/sessions  needs the API_SERVER_KEY as a Bearer token. Without it Hermes answers 401. Checked.
The Hermes dashboard (port 9119) did not answer from the job host. Not used.
The shape of /api/sessions with a key is NOT checked (no key in the job). The parser accepts a few shapes.
This module only reads. It never writes any Hermes setting or key.
"""

import json
import math
import os
from datetime import datetime, timezone
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait

from . import settings_store

TIMEOUT = 4.0  # per request; the overall deadline below is what the page waits
DEADLINE = 3.0
DEFAULT_URL = "http://127.0.0.1:8642"
LIMIT = 10
USER_AGENT = "fixer-hermes-status/1"


def base_url() -> str:
    return (settings_store.get("FIXER_HERMES_URL").strip() or DEFAULT_URL).rstrip("/")


def _get(path: str, key: str = "", base: str = "") -> tuple[int, object]:
    """GET one path. Return (http status, parsed JSON or None). Status 0 means no answer."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request((base or base_url()) + path, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310 - URL comes from .env
            code, raw = resp.status, resp.read(1 << 20)
    except urllib.error.HTTPError as e:
        code, raw = e.code, b""
    except Exception:  # noqa: BLE001 - any network failure means no answer
        return 0, None
    try:
        return code, (json.loads(raw) if raw else None)
    except ValueError:
        return code, None


def _text(v, n=120) -> str:
    return str(v).strip().replace("\n", " ")[:n] if v not in (None, "") else ""


TITLE_MAX = 60


def to_iso(v) -> str:
    """Epoch seconds (int, float or numeric text) or an ISO time as UTC ISO text. A bad value gives ''."""
    if isinstance(v, bool) or v in (None, ""):
        return ""
    try:
        if isinstance(v, (int, float)) or str(v).strip().replace(".", "", 1).isdigit():
            sec = float(v)
            if sec > 1e11:  # milliseconds
                sec /= 1000
            if not math.isfinite(sec) or sec <= 0:
                return ""
            return datetime.fromtimestamp(sec, timezone.utc).isoformat(timespec="seconds")
        dt = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
    except (ValueError, OverflowError, OSError):
        return ""
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")


def _title(s: dict) -> str:
    """One title format: the title, else the first 60 characters of the question with an ellipsis."""
    t = _text(s.get("title") or s.get("name"), 400)
    if t:
        return t[:TITLE_MAX] + ("…" if len(t) > TITLE_MAX else "")
    q = _text(s.get("preview") or s.get("question") or s.get("first_message"), 400)
    return q[:TITLE_MAX] + ("…" if len(q) > TITLE_MAX else "")


def _sessions(data) -> list[dict]:
    items = data
    if isinstance(data, dict):
        items = next((data[k] for k in ("sessions", "data", "items", "results") if isinstance(data.get(k), list)), [])
    out = []
    for s in (items if isinstance(items, list) else [])[:LIMIT]:
        if not isinstance(s, dict):
            continue
        out.append({
            "id": _text(s.get("id") or s.get("session_id"), 40),
            "title": _title(s),
            "source": _text(s.get("source") or s.get("platform"), 30),
            "model": _text(s.get("model"), 60),
            "when": to_iso(next((s[k] for k in ("last_active", "updated_at", "started_at", "created_at") if s.get(k) not in (None, "")), "")),
            "messages": s.get("message_count") if isinstance(s.get("message_count"), int) else None,
        })
    return out


def fetch() -> dict:
    """Return {"state": "up"|"down", "version", "sessions", "sessions_state"}.

    sessions_state: ok | no_key (key not set) | denied (401/403) | error (other failure).
    Health and sessions run in parallel under one DEADLINE. A request still running at the deadline counts as no answer.
    """
    key = os.environ.get("FIXER_HERMES_API_KEY", "").strip()
    base = base_url()  # read here, not in the pool threads: the deadline must not wait for a settings read
    pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="hermes")
    try:
        f_health = pool.submit(_get, "/health", "", base)
        f_sess = pool.submit(_get, f"/api/sessions?limit={LIMIT}", key, base) if key else None
        wait([f for f in (f_health, f_sess) if f], timeout=DEADLINE)

        def result(f):
            if f is None or not f.done() or f.exception() is not None:
                return 0, None
            return f.result()

        code, data = result(f_health)
        if code != 200 or not isinstance(data, dict) or data.get("status") != "ok":
            return {"state": "down", "version": "", "sessions": [], "sessions_state": "error"}
        res = {"state": "up", "version": _text(data.get("version"), 30), "sessions": [], "sessions_state": "no_key"}
        if not key:
            return res
        code, sdata = result(f_sess)
        if code == 200 and sdata is not None:
            res["sessions"], res["sessions_state"] = _sessions(sdata), "ok"
        else:
            res["sessions_state"] = "denied" if code in (401, 403) else "error"
        return res
    finally:
        pool.shutdown(wait=False, cancel_futures=True)  # never wait for a slow request
