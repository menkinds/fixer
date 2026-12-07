"""Read-only Hermes status for the FIXER screen.

Hermes API server (port 8642 on the NAS loopback):
  GET /health        open, no key. Returns {"status","platform","version"}. Checked on the real NAS Hermes 0.23.6.
  GET /api/sessions  needs the API_SERVER_KEY as a Bearer token. Without it Hermes answers 401. Checked.
The Hermes dashboard (port 9119) did not answer from the job host. Not used.
The shape of /api/sessions with a key is NOT checked (no key in the job). The parser accepts a few shapes.
This module only reads. It never writes any Hermes setting or key.
"""

import json
import os
import urllib.error
import urllib.request

TIMEOUT = 4.0
DEFAULT_URL = "http://127.0.0.1:8642"
LIMIT = 10
USER_AGENT = "fixer-hermes-status/1"


def base_url() -> str:
    return (os.environ.get("FIXER_HERMES_URL", "").strip() or DEFAULT_URL).rstrip("/")


def _get(path: str, key: str = "") -> tuple[int, object]:
    """GET one path. Return (http status, parsed JSON or None). Status 0 means no answer."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(base_url() + path, headers=headers, method="GET")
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
            "title": _text(s.get("title") or s.get("preview") or s.get("name")),
            "source": _text(s.get("source") or s.get("platform"), 30),
            "model": _text(s.get("model"), 60),
            "when": _text(s.get("last_active") or s.get("updated_at") or s.get("started_at") or s.get("created_at"), 40),
            "messages": s.get("message_count") if isinstance(s.get("message_count"), int) else None,
        })
    return out


def fetch() -> dict:
    """Return {"state": "up"|"down", "version", "sessions", "sessions_state"}.

    sessions_state: ok | no_key (key not set) | denied (401/403) | error (other failure).
    """
    code, data = _get("/health")
    if code != 200 or not isinstance(data, dict) or data.get("status") != "ok":
        return {"state": "down", "version": "", "sessions": [], "sessions_state": "error"}
    res = {"state": "up", "version": _text(data.get("version"), 30), "sessions": [], "sessions_state": "no_key"}
    key = os.environ.get("FIXER_HERMES_API_KEY", "").strip()
    if not key:
        return res
    code, sdata = _get(f"/api/sessions?limit={LIMIT}", key)
    if code == 200 and sdata is not None:
        res["sessions"], res["sessions_state"] = _sessions(sdata), "ok"
    else:
        res["sessions_state"] = "denied" if code in (401, 403) else "error"
    return res
