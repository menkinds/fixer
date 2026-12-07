"""Small GitHub REST client for CI polling and squash merge. Token from FIXER_GITHUB_TOKEN. Never logs the token."""

import json
import os
import re
import urllib.error
import urllib.request

TIMEOUT = 20.0
USER_AGENT = "fixer-tachikoma/0.4"
_PR_RE = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pull/(\d+)")


class GitHubError(Exception):
    def __init__(self, message: str, code: int = 0):
        super().__init__(message)
        self.code = code


def token() -> str:
    return os.environ.get("FIXER_GITHUB_TOKEN", "").strip()


def enabled() -> bool:
    return bool(token())


def parse_pr_url(url: str | None) -> tuple[str, int] | None:
    m = _PR_RE.match(url or "")
    return (m.group(1), int(m.group(2))) if m else None


def _request(method: str, path: str, body: dict | None = None, accept: str = "application/vnd.github+json"):
    req = urllib.request.Request(
        "https://api.github.com" + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {token()}", "Accept": accept, "User-Agent": USER_AGENT,
                 "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310 - fixed host
            raw = resp.read(8 << 20)
    except urllib.error.HTTPError as e:
        raise GitHubError(f"GitHub HTTP {e.code}", e.code) from None
    except Exception as e:  # noqa: BLE001
        raise GitHubError(f"GitHub call failed: {type(e).__name__}") from None
    if accept.endswith("diff"):
        return raw.decode("utf-8", "replace")
    return json.loads(raw) if raw else {}


def get_pr(repo: str, number: int) -> dict:
    """Return the PR with state, merged, mergeable_state, head sha and ref."""
    d = _request("GET", f"/repos/{repo}/pulls/{number}")
    return {"state": d.get("state"), "merged": bool(d.get("merged")), "mergeable_state": d.get("mergeable_state"),
            "head_sha": (d.get("head") or {}).get("sha"), "head_ref": (d.get("head") or {}).get("ref")}


def pr_diff(repo: str, number: int) -> str:
    return _request("GET", f"/repos/{repo}/pulls/{number}", accept="application/vnd.github.diff")


def check_runs(repo: str, sha: str) -> list[dict]:
    """Return [{name, status, conclusion}] for a commit (all pages)."""
    out: list[dict] = []
    for page in range(1, 6):
        d = _request("GET", f"/repos/{repo}/commits/{sha}/check-runs?per_page=100&page={page}")
        runs = d.get("check_runs") or []
        out += [{"name": r.get("name"), "status": r.get("status"), "conclusion": r.get("conclusion")} for r in runs]
        if len(runs) < 100:
            break
    return out


def merge_pr(repo: str, number: int, sha: str | None) -> str | None:
    """Squash merge. Return the merge commit sha. Raise GitHubError (405/409 mean not mergeable)."""
    d = _request("PUT", f"/repos/{repo}/pulls/{number}/merge",
                 {"merge_method": "squash", **({"sha": sha} if sha else {})})
    return d.get("sha")
