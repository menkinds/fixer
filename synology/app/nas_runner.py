"""nas-runner API client. Runs a named deploy task (for example bot-update-fixer) and reads its result.

URL from FIXER_NAS_RUNNER_URL, bearer token from FIXER_NAS_RUNNER_TOKEN.
Assumed API (the real one was not in the repo, see the PR questions):
  POST {URL}/tasks/{name}/run  -> {"id": "<run id>"}
  GET  {URL}/runs/{id}         -> {"status": "queued|running|done|failed", "output": "..."}
"""

import json
import os
import urllib.error
import urllib.request

TIMEOUT = 20.0
USER_AGENT = "fixer-tachikoma/0.4"


class RunnerError(Exception):
    pass


def enabled() -> bool:
    return bool(os.environ.get("FIXER_NAS_RUNNER_URL", "").strip() and os.environ.get("FIXER_NAS_RUNNER_TOKEN", "").strip())


def _call(method: str, path: str) -> dict:
    base = os.environ.get("FIXER_NAS_RUNNER_URL", "").strip().rstrip("/")
    req = urllib.request.Request(
        base + path, method=method, data=b"{}" if method == "POST" else None,
        headers={"Authorization": f"Bearer {os.environ.get('FIXER_NAS_RUNNER_TOKEN', '')}",
                 "Content-Type": "application/json", "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310 - URL comes from .env
            raw = resp.read(1 << 20)
    except urllib.error.HTTPError as e:
        raise RunnerError(f"nas-runner HTTP {e.code}") from None
    except Exception as e:  # noqa: BLE001
        raise RunnerError(f"nas-runner call failed: {type(e).__name__}") from None
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def start(task_name: str) -> str:
    """Start the deploy task. Return the run id."""
    data = _call("POST", f"/tasks/{task_name}/run")
    run = data.get("id") or data.get("run_id")
    if not run:
        raise RunnerError("nas-runner gave no run id")
    return str(run)


def status(run_id: str) -> tuple[str, str]:
    """Return (state, note). state: running | done | failed."""
    data = _call("GET", f"/runs/{run_id}")
    st = str(data.get("status") or "").lower()
    note = " ".join(str(data.get("output") or data.get("error") or "").split())[-300:]
    if st in ("done", "success", "succeeded", "ok", "completed"):
        return "done", note
    if st in ("failed", "error", "cancelled", "timeout"):
        return "failed", note
    return "running", note
