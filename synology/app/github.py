"""Small GitHub REST client for CI polling and squash merge. Token from FIXER_GITHUB_TOKEN. Never logs the token."""

import json
import os
import re
import time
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
            "head_sha": (d.get("head") or {}).get("sha"), "head_ref": (d.get("head") or {}).get("ref"),
            "base_ref": (d.get("base") or {}).get("ref"), "draft": bool(d.get("draft")), "node_id": d.get("node_id")}


def mark_ready(node_id: str) -> None:
    """Turn a draft PR into a normal one (GitHub merges no draft: HTTP 405). REST has no call for it, only GraphQL."""
    d = _request("POST", "/graphql", {
        "query": "mutation($id: ID!) { markPullRequestReadyForReview(input: {pullRequestId: $id}) "
                 "{ pullRequest { isDraft } } }", "variables": {"id": node_id}})
    if d.get("errors"):
        raise GitHubError("GitHub GraphQL: " + str((d["errors"][0] or {}).get("message", "error"))[:120])


def close_pr(repo: str, number: int, comment: str) -> None:
    """Leave a comment, then close the PR without merging."""
    _request("POST", f"/repos/{repo}/issues/{number}/comments", {"body": comment})
    _request("PATCH", f"/repos/{repo}/pulls/{number}", {"state": "closed"})


def pr_diff(repo: str, number: int) -> str:
    return _request("GET", f"/repos/{repo}/pulls/{number}", accept="application/vnd.github.diff")


def check_runs(repo: str, sha: str) -> list[dict]:
    """Return [{name, status, conclusion}] for a commit (all pages).

    A fine-grained token has no Checks permission (403): then read the GitHub Actions runs (Actions: read) instead.
    """
    try:
        return _runs(f"/repos/{repo}/commits/{sha}/check-runs", "check_runs")
    except GitHubError as e:
        if e.code != 403:
            raise
    return _runs(f"/repos/{repo}/actions/runs?head_sha={sha}", "workflow_runs")


def _runs(path: str, key: str) -> list[dict]:
    out: list[dict] = []
    sep = "&" if "?" in path else "?"
    for page in range(1, 6):
        d = _request("GET", f"{path}{sep}per_page=100&page={page}")
        runs = d.get(key) or []
        out += [{"name": r.get("name"), "status": r.get("status"), "conclusion": r.get("conclusion")} for r in runs]
        if len(runs) < 100:
            break
    return out


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None  # the log URL is a signed blob URL: fetch it without the token


_LOG_HIT = re.compile(r"FAILED|Error|error:|assert|Traceback|failed|✗")
_LOG_TS = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ")


def _job_log(repo: str, job_id: int) -> str:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/actions/jobs/{job_id}/logs",
        headers={"Authorization": f"Bearer {token()}", "User-Agent": USER_AGENT})
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=TIMEOUT) as resp:  # noqa: S310 - fixed host
            return resp.read(8 << 20).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Location") if e.code in (301, 302, 303, 307) else None
        if not loc:
            raise
    with urllib.request.urlopen(urllib.request.Request(loc, headers={"User-Agent": USER_AGENT}),  # noqa: S310
                                timeout=TIMEOUT) as resp:
        return resp.read(8 << 20).decode("utf-8", "replace")


def failed_log(repo: str, sha: str, limit: int = 3000) -> str:
    """The failing lines of the red GitHub Actions jobs of a commit, for a fix task prompt. "" when unreadable."""
    try:
        out = []
        runs = _request("GET", f"/repos/{repo}/actions/runs?head_sha={sha}&per_page=20").get("workflow_runs") or []
        for run in runs:
            if run.get("conclusion") != "failure":
                continue
            jobs = _request("GET", f"/repos/{repo}/actions/runs/{run['id']}/jobs").get("jobs") or []
            for job in jobs:
                if job.get("conclusion") != "failure":
                    continue
                lines = [_LOG_TS.sub("", ln) for ln in _job_log(repo, job["id"]).splitlines()]
                hits = [ln for ln in lines if _LOG_HIT.search(ln) and "DeprecationWarning" not in ln]
                out.append(f"## job {job.get('name')}\n" + "\n".join(hits[-40:]))
        text = "\n\n".join(out)
        return text[-limit:] if len(text) > limit else text
    except Exception:  # noqa: BLE001 - the log only helps; the fix task goes out without it
        return ""


REPO_CACHE_SECONDS = 600
_repo_cache: tuple[float, list[str]] = (0.0, [])


def list_repos() -> list[str]:
    """Repos the token can reach (not archived), cached 10 minutes. [] when off or on error. Never raise."""
    global _repo_cache
    if not enabled():
        return []
    at, repos = _repo_cache
    if repos and time.monotonic() - at < REPO_CACHE_SECONDS:
        return repos
    try:
        out: list[str] = []
        for page in range(1, 11):
            d = _request("GET", f"/user/repos?per_page=100&page={page}&sort=full_name")
            if not isinstance(d, list):
                break
            out += [r["full_name"] for r in d if isinstance(r, dict) and r.get("full_name") and not r.get("archived")]
            if len(d) < 100:
                break
        _repo_cache = (time.monotonic(), out)
        return out
    except GitHubError:
        return repos  # keep the last good list


CI_CACHE_SECONDS = 3600
_ci_cache: dict[str, tuple[float, bool]] = {}


def has_pr_ci(repo: str) -> bool | None:
    """True when a GitHub Actions run was ever started by a pull request in this repo (so a PR gets checks).
    Cached one hour. None when unknown (no token, or GitHub error). Never raises."""
    if not enabled():
        return None
    hit = _ci_cache.get(repo)
    if hit and time.monotonic() - hit[0] < CI_CACHE_SECONDS:
        return hit[1]
    try:
        d = _request("GET", f"/repos/{repo}/actions/runs?event=pull_request&per_page=1")
    except GitHubError:
        return hit[1] if hit else None
    found = bool(isinstance(d, dict) and d.get("total_count"))
    _ci_cache[repo] = (time.monotonic(), found)
    return found


def merge_pr(repo: str, number: int, sha: str | None) -> str | None:
    """Squash merge. Return the merge commit sha. Raise GitHubError (405/409 mean not mergeable)."""
    d = _request("PUT", f"/repos/{repo}/pulls/{number}/merge",
                 {"merge_method": "squash", **({"sha": sha} if sha else {})})
    return d.get("sha")
