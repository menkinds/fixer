"""Auto merge pipeline. After a job opens a PR, FIXER waits for CI, squash merges, deploys and checks main CI.

Lucy is woken (job_ended webhook with an event_type) only for exceptions.
Every FIXER action writes one event (actor tachikoma) with the Telegram line and the 문서함 entry.
Off unless FIXER_GITHUB_TOKEN is set: then every ended job wakes Lucy like before.
"""

import fnmatch
import os
import re
import threading
import time
import uuid
from datetime import timedelta, timezone

from . import db, events, github, lucy_webhook, nas_runner
from .config import load_settings
from .logging_setup import get_logger

log = get_logger("fixer.automerge")

ACTOR = "tachikoma"
DEFAULT_ON = {"menkinds/fixer": "bot-update-fixer", "menkinds/parts": "bot-update-parts"}
NO_CI_DEFAULT = {"menkinds/parts", "menkinds/studios"}
ACTIVE = ("ci_wait", "deploy_wait", "mainci_wait")
GOOD_CONCLUSIONS = ("success", "neutral", "skipped")
# A review PR that blocks other tasks of its repo (no time limit there, a person must act):
CI_FIX_AFTER_HOURS = 0.25  # its CI is red this long: FIXER makes one task that fixes that PR
CONFLICT_WAKE_AFTER_HOURS = 2  # a merge conflict this long: Lucy is woken
MAX_CI_FIX_TASKS = 3       # fix tasks for one PR; after that Lucy decides (fix by hand or close the PR)
STALL_ALERT_HOURS = 1      # blocked this long: one Telegram alert a day
CONFLICT = "conflict"      # ci_result of a review PR that GitHub reports as dirty (merge conflict)
CHECK_FAIL = "PR 상태를 확인하지 못함"  # pipeline note prefix when the PR state could not be read
_lock = threading.RLock()

# ---- policy ----------------------------------------------------------------


CI_MODES = ("auto", "on", "off")


def _ensure_ci_mode() -> None:
    """repo_policy.ci_mode: NULL or 'auto' = found from GitHub, 'on'/'off' = set by hand. Old rows become auto."""
    conn = db.connect()
    try:
        if "ci_mode" not in {r[1] for r in conn.execute("PRAGMA table_info(repo_policy)")}:
            conn.execute("ALTER TABLE repo_policy ADD COLUMN ci_mode TEXT")
            conn.commit()
    finally:
        conn.close()


def stored_ci(repo: str) -> bool | None:
    """The CI flag the background loop stored. None when it never read this repo."""
    conn = db.connect()
    try:
        r = conn.execute("SELECT has_ci FROM gh_ci WHERE repo = ?", (repo,)).fetchone()
    finally:
        conn.close()
    return None if r is None else bool(r[0])


def _ci(repo: str, mode: str, fallback: bool, live: bool = True) -> tuple[bool, bool | None]:
    """(has_ci, detected). auto uses the GitHub answer; when GitHub cannot tell, the fallback.
    live=False reads only the database (the web page). live=True may call GitHub (the merge pipeline)."""
    detected = (github.has_pr_ci(repo) if live else stored_ci(repo)) if mode == "auto" else None
    if mode == "on":
        return True, detected
    if mode == "off":
        return False, detected
    return (fallback if detected is None else detected), detected


def default_policy(repo: str, live: bool = True) -> dict:
    has_ci, detected = _ci(repo, "auto", repo not in NO_CI_DEFAULT, live)
    return {"repo": repo, "auto_merge": repo in DEFAULT_ON, "deploy_task": DEFAULT_ON.get(repo, ""),
            "has_ci": has_ci, "ci_mode": "auto", "ci_detected": detected, "saved": False}


def get_policy(repo: str, live: bool = True) -> dict:
    """live=False: no GitHub call (the CI flag comes from the database)."""
    _ensure_ci_mode()
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM repo_policy WHERE repo = ?", (repo,)).fetchone()
    finally:
        conn.close()
    if r is None:
        return default_policy(repo, live)
    mode = r["ci_mode"] if r["ci_mode"] in CI_MODES else "auto"
    has_ci, detected = _ci(repo, mode, bool(r["has_ci"]), live)
    return {"repo": repo, "auto_merge": bool(r["auto_merge"]), "deploy_task": r["deploy_task"] or "",
            "has_ci": has_ci, "ci_mode": mode, "ci_detected": detected, "saved": True}


def set_policy(repo: str, auto_merge: bool, deploy_task: str, has_ci: bool | str = "auto") -> dict:
    """has_ci: True/'on' or False/'off' sets CI by hand; 'auto' lets FIXER find it on GitHub."""
    mode = {True: "on", False: "off"}.get(has_ci, has_ci) if isinstance(has_ci, bool) else has_ci
    if mode not in CI_MODES:
        raise db.TaskError("ci must be auto, on or off", 400)
    _ensure_ci_mode()
    repo = db.norm_repo(repo) or ""
    if not repo:
        raise db.TaskError("repo is required", 400)
    deploy_task = (deploy_task or "").strip()
    if deploy_task and not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", deploy_task):
        raise db.TaskError("deploy task name has bad characters", 400)
    with db.immediate() as conn:
        conn.execute(
            "INSERT INTO repo_policy (repo, auto_merge, deploy_task, has_ci, ci_mode, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(repo) DO UPDATE SET auto_merge = excluded.auto_merge, deploy_task = excluded.deploy_task,"
            " has_ci = excluded.has_ci, ci_mode = excluded.ci_mode, updated_at = excluded.updated_at",
            (repo, int(auto_merge), deploy_task or None, int(mode != "off"), mode, db._now()))
    return get_policy(repo)


def stored_github_repos() -> list[str]:
    conn = db.connect()
    try:
        return [r[0] for r in conn.execute("SELECT repo FROM gh_repos")]
    finally:
        conn.close()


def known_repos(listed: list[str] | None = None) -> list[str]:
    """listed = a GitHub repo list the caller already has. None = the list the background loop stored (no GitHub call).
    With a GitHub list, a repo known only from old tasks stays while it is on GitHub or has an unfinished task:
    a deleted repo does not stay on the page forever. Without a list, every task repo stays."""
    conn = db.connect()
    try:
        saved = [r[0] for r in conn.execute("SELECT repo FROM repo_policy")]
        stored = [r[0] for r in conn.execute("SELECT repo FROM gh_repos")] if listed is None else listed
        if stored:
            used = [r[0] for r in conn.execute(
                "SELECT DISTINCT repo FROM tasks WHERE repo IS NOT NULL AND repo != ''"
                " AND status NOT IN ('done', 'closed', 'archived')")]
        else:
            used = [r[0] for r in conn.execute("SELECT DISTINCT repo FROM tasks WHERE repo IS NOT NULL AND repo != ''")]
    finally:
        conn.close()
    env = [x.strip() for x in load_settings().values["FIXER_REPOS"].split(",") if x.strip()]
    return sorted(set(saved) | set(used) | set(DEFAULT_ON) | set(env) | set(stored))


def refresh_github() -> dict:
    """Background job. Read the GitHub repo list and the CI flags, store them. Never raise. The web page never calls this."""
    if not github.enabled():
        return {"repos": 0, "ci": 0}
    t0 = time.monotonic()
    listed = github.list_repos()
    now = db._now()
    if listed:  # an empty answer is an error or a token without repos: keep the last stored list
        with db.immediate() as conn:
            conn.execute("DELETE FROM gh_repos")
            conn.executemany("INSERT INTO gh_repos (repo, seen_at) VALUES (?, ?)", [(r, now) for r in listed])
    done = 0
    for repo in known_repos([]) + listed:
        try:
            found = github.has_pr_ci(repo)  # cached one hour inside github.py
        except Exception as e:  # noqa: BLE001
            log.warning("ci read failed: %s", type(e).__name__)
            continue
        if found is None:
            continue
        with db.immediate() as conn:
            conn.execute("INSERT INTO gh_ci (repo, has_ci, checked_at) VALUES (?, ?, ?)"
                         " ON CONFLICT(repo) DO UPDATE SET has_ci = excluded.has_ci, checked_at = excluded.checked_at",
                         (repo, int(found), db._now()))
        done += 1
    log.debug("refresh_github repos=%d ci=%d ms=%d", len(listed), done, (time.monotonic() - t0) * 1000)
    return {"repos": len(listed), "ci": done}


def policies_from_db(repos: list[str]) -> list[dict]:
    """Same rows as get_policy(r, live=False), read with one connection and two queries."""
    _ensure_ci_mode()
    conn = db.connect()
    try:
        saved = {r["repo"]: r for r in conn.execute("SELECT * FROM repo_policy")}
        stored = {r[0]: bool(r[1]) for r in conn.execute("SELECT repo, has_ci FROM gh_ci")}
    finally:
        conn.close()
    out = []
    for repo in repos:
        r = saved.get(repo)
        mode = "auto" if r is None or r["ci_mode"] not in CI_MODES else r["ci_mode"]
        detected = stored.get(repo) if mode == "auto" else None
        fallback = repo not in NO_CI_DEFAULT if r is None else bool(r["has_ci"])
        has_ci = True if mode == "on" else False if mode == "off" else (fallback if detected is None else detected)
        out.append({"repo": repo, "auto_merge": repo in DEFAULT_ON if r is None else bool(r["auto_merge"]),
                    "deploy_task": DEFAULT_ON.get(repo, "") if r is None else (r["deploy_task"] or ""),
                    "has_ci": has_ci, "ci_mode": mode, "ci_detected": detected, "saved": r is not None})
    return out


def filter_repos(repos: list[str], q: str) -> list[str]:
    q = (q or "").strip().lower()
    return [r for r in repos if q in r.lower()] if q else repos


def page_policies(page=1, q: str = "") -> tuple[list[dict], int]:
    """All repos (saved, used, default), optional name search, 100 per page. Read only the database. Return (rows, total)."""
    from . import paging

    repos = filter_repos(known_repos(), q)
    _, _, offset = paging.clamp(page, len(repos))
    return policies_from_db(repos[offset:offset + paging.PAGE_SIZE]), len(repos)


# ---- merge rules -------------------------------------------------------------

HIGH_RISK_NAME = re.compile(r"(auth|token|secret|permission|access)", re.I)
DROP_RE = re.compile(r"\b(drop\s+(table|column|index|database|schema)|delete\s+from|truncate\b)", re.I)
CHMOD_RE = re.compile(r"\b(chmod|chown)\b")
SOCK_RE = re.compile(r"docker\.sock")
RISK_GLOBS = ("Dockerfile", "*/Dockerfile", "Dockerfile.*", "*/Dockerfile.*", "docker-compose*", "*/docker-compose*",
              "*.env*", ".github/workflows/*", "*/.github/workflows/*")


def diff_files(diff: str) -> list[str]:
    return list(dict.fromkeys(m.group(2) for m in re.finditer(r"^diff --git a/(.+?) b/(.+)$", diff, re.M)))


def risky_file(path: str) -> str | None:
    """Reason a changed path is high risk, else None."""
    base = path.rsplit("/", 1)[-1]
    for g in RISK_GLOBS:
        if fnmatch.fnmatch(path, g) or fnmatch.fnmatch(base, g):
            return f"high_risk_file:{path}"
    if HIGH_RISK_NAME.search(path):
        return f"high_risk_file:{path}"
    return None


def diff_risks(diff: str) -> list[str]:
    """Rule names the diff breaks (file list, migrations that drop data, chmod/chown, docker.sock)."""
    out: list[str] = []
    cur = ""
    for line in diff.splitlines():
        m = re.match(r"^diff --git a/(.+?) b/(.+)$", line)
        if m:
            cur = m.group(2)
            r = risky_file(cur)
            if r:
                out.append(r)
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        added = line[1:]
        if re.search(r"migrat", cur, re.I) and DROP_RE.search(added):
            out.append(f"destructive_migration:{cur}")
        if CHMOD_RE.search(added):
            out.append("adds_chmod_chown")
        if SOCK_RE.search(added):
            out.append("adds_docker_sock")
    return list(dict.fromkeys(out))


def test_summary_ok(summary: str) -> bool:
    """No CI: the job summary must report tests and 0 failed."""
    failed = [int(n) for n in re.findall(r"(\d+)\s+(?:failed|failures?|실패)", summary, re.I)]
    failed += [int(n) for n in re.findall(r"(?:failed|failures?|실패)\s*[:=]\s*(\d+)", summary, re.I)]
    passed = re.search(r"\d+\s+(?:passed|통과)|(?:passed|통과)\s*[:=]\s*\d+", summary, re.I)
    return bool(failed or passed) and all(n == 0 for n in failed) and (bool(passed) or 0 in failed)


def check_rules(row: dict, policy: dict, pr: dict, diff: str | None, runs: list[dict] | None,
                open_questions: int) -> list[str]:
    """Names of the merge rules that fail. Empty list = the PR may be merged."""
    bad: list[str] = []
    if policy["has_ci"]:
        if not runs or any(r["status"] != "completed" or r["conclusion"] not in GOOD_CONCLUSIONS for r in runs):
            bad.append("ci_not_green")
    elif not test_summary_ok(row.get("test_summary") or ""):
        bad.append("no_ci_test_summary_not_zero_failed")
    if pr.get("mergeable_state") != "clean":
        bad.append(f"mergeable_state_{pr.get('mergeable_state')}")
    if pr.get("draft"):
        bad.append("draft_pr")  # e.g. a job that timed out: only the owner's approval turns it ready
    if open_questions:
        bad.append("open_questions")
    if diff is None:
        bad.append("diff_unavailable")
    else:
        bad += diff_risks(diff)
    return bad


# ---- pipeline rows --------------------------------------------------------------


def get_row(task_id: str) -> dict | None:
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM task_pipeline WHERE task_id = ?", (task_id,)).fetchone()
    finally:
        conn.close()
    return dict(r) if r else None


def _upd(task_id: str, **f) -> None:
    f["updated_at"] = db._now()
    with db.immediate() as conn:
        conn.execute(f"UPDATE task_pipeline SET {', '.join(k + ' = ?' for k in f)} WHERE task_id = ?",
                     (*f.values(), task_id))


def _stage(task_id: str, stage: str, **f) -> None:
    _upd(task_id, stage=stage, stage_since=db._now(), **f)


def _open_row(task: dict, job_id: str, summary: str) -> dict:
    now = db._now()
    with db.immediate() as conn:
        conn.execute(
            "INSERT INTO task_pipeline (task_id, repo, job_id, pr_url, stage, test_summary, stage_since, created_at,"
            " updated_at) VALUES (?, ?, ?, ?, 'review', ?, ?, ?, ?)"
            " ON CONFLICT(task_id) DO UPDATE SET job_id = excluded.job_id,"
            " pr_url = COALESCE(task_pipeline.pr_url, excluded.pr_url), pr_state = 'open', stage = 'review',"
            " test_summary = excluded.test_summary, ci_result = NULL, merge_result = NULL, deploy_run = NULL,"
            " deploy_result = NULL, main_ci_result = NULL, stage_since = excluded.stage_since,"
            " updated_at = excluded.updated_at",
            (task["id"], task["repo"], job_id, task.get("pr_url"), summary[-3000:], now, now, now))
    return get_row(task["id"])  # type: ignore[return-value]


def list_pipelines(page=1) -> tuple[list[dict], int]:
    from . import paging

    conn = db.connect()
    try:
        total = conn.execute("SELECT COUNT(*) FROM task_pipeline").fetchone()[0]
        _, _, offset = paging.clamp(page, total)
        rows = conn.execute(
            "SELECT p.*, t.title AS title, t.lane AS lane FROM task_pipeline p LEFT JOIN tasks t ON t.id = p.task_id"
            " ORDER BY p.updated_at DESC LIMIT ? OFFSET ?", (paging.PAGE_SIZE, offset)).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows], total


# ---- the per-repo lock ----------------------------------------------------------


def repo_blocker(task: dict) -> str | None:
    """Why this task must wait: another job of the same repo is running, or its PR is open. None = go."""
    wait = repo_wait(task)
    return wait["reason"] if wait else None


def repo_wait(task: dict) -> dict | None:
    """The task this one waits for, or None.

    Keys: reason, task_id, lane, title, stage, until (UTC text or None: no time limit, a person must act).
    `until` is the latest time the blocker leaves its stage by itself (it times out there). An estimate.
    """
    mine = repo_set(task)
    if not mine:
        return None
    conn = db.connect()
    try:
        for r in conn.execute(
                "SELECT id, lane, title, timeout_min, updated_at, repo, extra_repos FROM tasks WHERE id != ?"
                " AND repo IS NOT NULL AND (status = 'running' OR dispatch_status = 'sending')", (task["id"],)):
            shared = sorted(mine & repo_set(dict(r)))
            if shared:
                minutes = r["timeout_min"] or load_settings().hook_timeout_min
                return {"reason": f"같은 저장소({shared[0]})에서 다른 작업이 실행 중이라 기다립니다: {r['title'][:60]}",
                        "task_id": r["id"], "lane": r["lane"], "title": r["title"], "stage": "running",
                        "until": _plus(r["updated_at"], minutes * 60)}
        stages = ACTIVE + (("review",) if github.enabled() else ())
        found = None
        for r in conn.execute(
                "SELECT t.id, t.lane, t.title, t.extra_repos, t.fix_pr, t.status, p.repo, p.stage, p.stage_since, p.pr_url,"
                " p.note, p.ci_result FROM task_pipeline p JOIN tasks t ON t.id = p.task_id WHERE p.task_id != ?"
                f" AND p.stage IN ({','.join('?' * len(stages))}) AND (p.stage != 'review' OR p.pr_state = 'open')"
                " AND t.status NOT IN ('closed', 'archived')", (task["id"], *stages)):
            shared = sorted(mine & repo_set(dict(r)))
            # a task that fixes this very PR, or any PR of its fix chain, must not wait for it
            if shared and not _fixes_pr(task, r["pr_url"]) and not chain_kind(task, dict(r)):
                found = (dict(r), shared[0])
                break
    finally:
        conn.close()
    if not found:
        return None
    r, repo = found
    limit = {"ci_wait": 1, "mainci_wait": 1, "deploy_wait": 2}.get(r["stage"])
    check = r["note"] if (r.get("note") or "").startswith(CHECK_FAIL) else ""
    state = _pr_state_note(r) if r["stage"] == "review" else ""
    return {"reason": f"같은 저장소({repo})의 PR이 아직 열려 있어 기다립니다: {r['title'][:60]}"
                      + (f" · {state}" if state else "") + (f" · {check}" if check else ""),
            "check_error": check or None,
            "task_id": r["id"], "lane": r["lane"], "title": r["title"], "stage": r["stage"],
            "until": _plus(r["stage_since"], limit * _timeout_seconds()) if limit else None}


def _pr_state_note(r: dict) -> str:
    """Short Korean state of a Lucy-owned open PR for the wait note, e.g. 'PR #158: CI 통과, 머지 대기'."""
    ref = github.parse_pr_url(r.get("pr_url"))
    if not ref:
        return ""
    ci = {"green": "CI 통과, 머지 대기", "red": "CI 실패, 수정 필요", "timeout": "CI 시간 초과, 확인 필요",
          CONFLICT: "충돌, 해결 필요"}
    return f"PR #{ref[1]}: " + ci.get(r.get("ci_result") or "", "CI 확인 중")


def _fixes_pr(task: dict, pr_url: str | None) -> bool:
    """True when task.fix_pr names this PR. A bare number needs a PR URL in one of the task repos."""
    fix = (task.get("fix_pr") or "").strip()
    pr = github.parse_pr_url(pr_url)
    if not fix or not pr:
        return False
    target = github.parse_pr_url(fix)
    if target:
        return target == pr
    return fix.isdigit() and int(fix) == pr[1] and pr[0] in repo_set(task)


def _same_fix(a: dict, b: dict) -> bool:
    """True when both tasks have a fix_pr and name the same PR (a bare number is read in the task repos)."""
    fa, fb = (a.get("fix_pr") or "").strip(), (b.get("fix_pr") or "").strip()
    if not fa or not fb:
        return False
    ua, ub = github.parse_pr_url(fa), github.parse_pr_url(fb)
    if ua and ub:
        return ua == ub
    if ua:
        return fb.isdigit() and int(fb) == ua[1] and ua[0] in repo_set(b)
    if ub:
        return fa.isdigit() and int(fa) == ub[1] and ub[0] in repo_set(a)
    return fa.isdigit() and fa == fb and bool(repo_set(a) & repo_set(b))


def _fix_target(task: dict) -> tuple[str, int] | None:
    """(repo, number) of PR N named by task.fix_pr, or None when it cannot be told."""
    fix = (task.get("fix_pr") or "").strip()
    ref = github.parse_pr_url(fix)
    if ref:
        return ref
    repos = sorted(repo_set(task))
    return (repos[0], int(fix)) if fix.isdigit() and repos else None


def chain_kind(task: dict, other: dict) -> str | None:
    """Why an open PR of another task is part of this task's fix chain, or None.

    'same_fix': the other task has the same repo and the same fix_pr N.
    'stacked': the other PR has the head branch of PR N as its base branch.
    PR N itself is not in the chain here (see _fixes_pr). A GitHub error means: not in the chain.
    """
    if not task.get("fix_pr"):
        return None
    if _same_fix(task, other):
        return "same_fix"
    if not github.enabled():
        return None
    other_ref, target = github.parse_pr_url(other.get("pr_url")), _fix_target(task)
    if not other_ref or not target or other_ref == target:
        return None
    try:
        heads = {h for h in (task.get("base"), github.get_pr(*target).get("head_ref")) if h}
        base = github.get_pr(*other_ref).get("base_ref")
    except github.GitHubError:
        return None
    return "stacked" if base and base in heads else None


CHAIN_NOTE = {"stacked": "수정 PR이 쌓인 PR(원래 PR 브랜치 위)이라 기다리지 않습니다.",
              "same_fix": "같은 PR을 고친 이전 수정 PR이라 기다리지 않습니다."}


def supersede_chain(task: dict) -> list[str]:
    """Close the older fix PRs (same repo, same fix_pr) of finished tasks: this task replaces them.

    Only a PR in the review stage whose task is done/closed/archived is closed. PR N and PRs outside the chain stay open.
    Returns the closed PR urls.
    """
    if not task.get("fix_pr") or not github.enabled():
        return []
    target = _fix_target(task)
    conn = db.connect()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT t.*, p.pr_url AS p_url FROM task_pipeline p JOIN tasks t ON t.id = p.task_id"
            " WHERE p.task_id != ? AND p.stage = 'review' AND p.pr_state = 'open' AND t.status IN ('done', 'closed', 'archived')",
            (task["id"],))]
    finally:
        conn.close()
    closed = []
    for r in rows:
        ref = github.parse_pr_url(r["p_url"])
        if not ref or ref == target or not (repo_set(task) & repo_set(r)) or not _same_fix(task, r):
            continue
        try:
            github.close_pr(*ref, f"Superseded by FIXER task {task['id']}")
        except github.GitHubError as e:
            log.warning("closing superseded PR %s failed: %s", r["p_url"], type(e).__name__)
            continue
        _upd(r["id"], pr_state="closed")
        _close_review(r["id"], "closed")
        _ev("pr_closed", "info", r, f"FIXER 작업 {task['id']}가 대체해 이전 수정 PR을 닫음: {r['p_url']}")
        closed.append(r["p_url"])
    return closed


def fix_skip(task: dict) -> dict | None:
    """The open PR stage this task skips the repo wait for (it fixes that PR), or None. Keys: task_id, lane, title, pr_url."""
    if not task.get("fix_pr"):
        return None
    mine = repo_set(task)
    stages = ACTIVE + (("review",) if github.enabled() else ())
    conn = db.connect()
    try:
        for r in conn.execute(
                "SELECT t.id, t.lane, t.title, t.extra_repos, t.fix_pr, p.repo, p.pr_url FROM task_pipeline p"
                " JOIN tasks t ON t.id = p.task_id WHERE p.task_id != ?"
                f" AND p.stage IN ({','.join('?' * len(stages))}) AND (p.stage != 'review' OR p.pr_state = 'open')"
                " AND t.status NOT IN ('closed', 'archived')", (task["id"], *stages)):
            if not mine & repo_set(dict(r)):
                continue
            if _fixes_pr(task, r["pr_url"]):
                return {"task_id": r["id"], "lane": r["lane"], "title": r["title"], "pr_url": r["pr_url"]}
            kind = chain_kind(task, dict(r))
            if kind:
                return {"task_id": r["id"], "lane": r["lane"], "title": r["title"], "pr_url": r["pr_url"],
                        "chain": CHAIN_NOTE[kind]}
    finally:
        conn.close()
    return None


def repo_set(task: dict) -> set[str]:
    """The main repo plus all extra_repos of a task. Empty values are dropped."""
    names = [task.get("repo"), *(task.get("extra_repos") or "").split(",")]
    return {n.strip() for n in names if n and n.strip()}


def _plus(since: str | None, seconds: int) -> str | None:
    t = db.parse_ts(since)
    if t is None:
        return None
    return (t + timedelta(seconds=seconds)).astimezone(timezone.utc).isoformat(timespec="seconds")


def recheck(task: dict) -> str:
    """Owner asked to try again now: move the blocking pipeline row (CI, deploy, main CI, open PR) from live GitHub
    data and run one dispatch pass. It never skips the repo lock or the order.

    Return: "sent" (the task left waiting_repo), "released" (nothing blocks it but it is not sent yet),
    "waiting" (a blocker is still there), "failed" (the check itself failed; the next tick tries again)."""
    from . import tachikoma

    failed = False
    wait = repo_wait(task)
    if wait and wait["stage"] in ACTIVE + ("review",):
        failed = advance(wait["task_id"]) == "error"
    tachikoma.run_pass()
    fresh = db.get_task(task["id"]) or task
    if fresh.get("dispatch_status") != "waiting_repo" or fresh["status"] != task["status"]:
        return "sent"
    wait = repo_wait(fresh)
    if wait:
        return "failed" if failed or wait.get("check_error") else "waiting"
    return "failed" if failed else "released"


# ---- waking Lucy ------------------------------------------------------------------


def wake(task_id: str, event_type: str, rules: list[str] | None = None, detail: str = "") -> None:
    """Send the one job_ended webhook for this job. Mark the pipeline as Lucy's."""
    task = db.get_task(task_id)
    row = get_row(task_id)
    if task is None:
        return
    if row:
        _stage(task_id, "review", note=(detail or event_type)[:300])
    job_id = (row or {}).get("job_id") or task.get("job_id") or ""
    lucy_webhook.notify(task, job_id, (row or {}).get("test_summary") or task.get("result_note") or "",
                        event_type=event_type, rules=rules, detail=detail)


REVIEW_AGENT = "tachikoma"  # old FIXER-made "PR 병합 확인 필요" questions: no new one is made, open ones still close


def _close_review(task_id: str, how: str) -> None:
    """The PR landed or closed: close every open question linked to it (short note, no Lucy wake)."""
    try:
        task = db.get_task(task_id)
        row = get_row(task_id)
        urls = [x for x in [(row or {}).get("pr_url"), (task or {}).get("pr_url")] if x]
        urls += [x["pr_url"] for x in ((task or {}).get("extra_prs") or []) if x.get("pr_url")]
        db.close_pr_questions(task_id, urls, f"(자동으로 닫힘) PR {how}")
    except Exception as e:  # noqa: BLE001
        log.warning("closing PR questions %s failed: %s", task_id, type(e).__name__)


def _ev(kind: str, result: str, task: dict, note: str) -> None:
    events.record(kind, result, actor=ACTOR, task_id=task["id"], repo=task["repo"], pr=task.get("pr_url"), note=note)


# ---- job end entry point -------------------------------------------------------------


def on_job_end(task: dict, outcome: str, summary: str, full_text: str = "") -> None:
    """Called when a hook job ended. outcome: questions | done | failed | retry. Never raises into the scheduler."""
    job_id = task.get("job_id") or ""
    if outcome == "questions" or task["status"] == "needs_answer":
        if task.get("pr_url"):
            _open_row(task, job_id, full_text or summary)
        lucy_webhook.notify(task, job_id, summary, event_type="questions")  # lists the questions; kept as before
        return
    if outcome != "done" or not task.get("pr_url") or not github.parse_pr_url(task["pr_url"]):
        # a failed job, or a job without a PR: nothing to merge
        retry = outcome == "retry" and task["status"] != "escalated"  # FIXER sends it to Lara again by itself
        if lucy_webhook.wakes_lucy("job_ended", has_pr=bool(task.get("pr_url")), retry_scheduled=retry):
            lucy_webhook.notify(task, job_id, summary, event_type="needs_review",
                                detail=None if outcome == "done" else f"job {outcome}")
        else:
            _ev("other", "info", task, f"작업이 실패해 라라에게 다시 보낼 예정(루시는 깨우지 않음): {summary[:150]}")
        return
    row = _open_row(task, job_id, full_text or summary)
    policy = get_policy(task["repo"] or "")
    if not github.enabled():
        lucy_webhook.notify(task, job_id, summary, event_type="needs_review", detail="github token is not set")
        return
    if not policy["auto_merge"]:
        wake(task["id"], "needs_review", ["auto_merge_off"], "auto merge is off for this repo")
        return
    if db.extra_repo_list(task):  # the PRs of a multi-repo task must land together: a person merges them
        wake(task["id"], "needs_review", ["multi_repo"], "multi-repo task: merge its PRs by hand")
        return
    _stage(task["id"], "ci_wait")
    advance(row["task_id"])


# ---- the state machine ---------------------------------------------------------------


def _timeout_seconds() -> int:
    return int(load_settings().values["FIXER_CI_TIMEOUT_MIN"]) * 60


def _age(since: str | None) -> float:
    a, b = db.parse_ts(since), db.parse_ts(db._now())
    return (b - a).total_seconds() if a and b else 0.0


def _make_conflict_task(task: dict, row: dict, branch: str | None) -> dict:
    branch = branch or task.get("job_branch") or ""
    prompt = (f"# Task: [충돌 해결] {task['title']} ({task['repo']})\n\n"
              f"PR {row['pr_url']} has a merge conflict with main. Merge origin/main into the same branch"
              f" `{branch}`, keep both changes, run all tests, and push to that same branch."
              " Do not open a new PR; the existing PR is updated by the push.")
    new = db.create_task(task["lane"], f"[충돌 해결] {task['title']}"[:200], body=f"원래 작업: {task['id']}",
                         triage="now", repo=task["repo"], prompt=prompt,
                         timeout_min=task.get("timeout_min"), base=branch if branch and db._BASE.match(branch) else None)
    now = db._now()
    with db.immediate() as conn:
        conn.execute(
            "INSERT INTO task_pipeline (task_id, repo, pr_url, stage, conflict_count, stage_since, created_at, updated_at)"
            " VALUES (?, ?, ?, 'pending', ?, ?, ?, ?)",
            (new["id"], task["repo"], row["pr_url"], row["conflict_count"] + 1, now, now, now))
    return new


def drop_stale_conflict(task: dict) -> bool:
    """A conflict follow-up whose PR is already merged or closed has nothing to do: close it, do not send it.

    Return True when the task was closed. On any GitHub error return False (the task is sent as before).
    """
    row = get_row(task["id"])
    if not row or row.get("stage") != "pending" or not (row.get("conflict_count") or row.get("note") == "ci_fix") \
            or not github.enabled():
        return False
    parsed = github.parse_pr_url(row.get("pr_url"))
    if not parsed:
        return False
    try:
        pr = github.get_pr(*parsed)
    except github.GitHubError:
        return False
    if not pr["merged"] and pr["state"] != "closed":
        return False
    how = "병합됨" if pr["merged"] else "닫힘"
    db.set_task_status(task["id"], "closed")
    _stage(task["id"], "done", note=f"원래 PR이 이미 {how}: 충돌 해결 작업을 보내지 않고 닫음")
    _ev("task_closed", "info", task, f"충돌 해결 작업을 보내지 않고 닫음: 원래 PR {row['pr_url']} 이미 {how}")
    log.info("task %s closed: conflict PR already %s", task["id"], "merged" if pr["merged"] else "closed")
    return True


def _conflict(task: dict, row: dict, pr: dict) -> None:
    if row["conflict_count"] >= 1:  # the follow-up task conflicted again
        wake(task["id"], "conflict", ["second_conflict"], "merge conflict again after the follow-up task")
        return
    new = _make_conflict_task(task, row, pr.get("head_ref"))
    _stage(task["id"], "handed_off", note=f"conflict: follow-up task {new['id']}")
    log.info("task %s conflict: follow-up %s created", task["id"], new["id"])
    from . import tachikoma

    tachikoma.kick()


def advance(task_id: str) -> str:
    """Move one pipeline row as far as it can go now. Return the stage after. Never raises."""
    with _lock:
        try:
            return _advance(task_id)
        except Exception as e:  # noqa: BLE001 - one bad row must not stop the tick
            log.warning("pipeline %s failed: %s", task_id, type(e).__name__)
            return "error"


def _advance(task_id: str) -> str:
    row, task = get_row(task_id), db.get_task(task_id)
    if row is None or task is None:
        return "none"
    stage = row["stage"]
    if stage == "ci_wait":
        _ci_wait(task, row)
    elif stage == "deploy_wait":
        _deploy_wait(task, get_row(task_id))  # type: ignore[arg-type]
    elif stage == "mainci_wait":
        _mainci_wait(task, row)
    elif stage == "review":
        _refresh_pr_state(task, row)
    return (get_row(task_id) or row)["stage"]


def _refresh_pr_state(task: dict, row: dict) -> None:
    """Lucy-owned PRs: learn when they are merged or closed so the repo lock opens.

    A failed read is kept in the pipeline note (shown in the wait reason of the tasks behind it).
    An open PR that blocks other tasks gets a fix task (red CI) and a daily alert (blocked long)."""
    if row["pr_state"] != "open" or not github.enabled():
        return
    ref = github.parse_pr_url(row["pr_url"])
    if not ref:
        _check_failed(task, row, "PR 주소를 읽지 못함")
        return
    try:
        pr = github.get_pr(*ref)
    except github.GitHubError as e:
        _check_failed(task, row, f"GitHub 응답 오류 ({type(e).__name__})")
        return
    if (row.get("note") or "").startswith(CHECK_FAIL):
        _upd(task["id"], note=None)  # read again fine
    if pr["merged"]:
        _upd(task["id"], pr_state="merged")
        _close_review(task["id"], "merged")
    elif pr["state"] == "closed":
        _upd(task["id"], pr_state="closed")
        _close_review(task["id"], "closed")
    elif not _close_if_replaced(task, row, ref, pr):
        if pr["mergeable_state"] == "dirty":
            _upd(task["id"], ci_result=CONFLICT)
        elif row.get("ci_result") == CONFLICT:
            _upd(task["id"], ci_result=None)
        if not _review_after_fix(task, row, ref, pr):
            _review_stall(task, get_row(task["id"]) or row, ref, pr)


def _close_if_replaced(task: dict, row: dict, ref: tuple[str, int], pr: dict) -> bool:
    """A fix task (fix_pr = this PR) re-applied the change in its own PR and that PR merged into another branch
    (main), not into this PR's branch: this PR is replaced. Close it so the repo lock opens. Return True when closed."""
    for t in _landed_fix_tasks(row, ref):
        base = t.get("fix_base")
        if not base or base == pr.get("head_ref"):
            continue
        try:
            github.close_pr(*ref, f"{t['pr_url']}에서 같은 변경을 {base}에 다시 적용해 병합했으므로 FIXER가 이 PR을 닫습니다.")
        except github.GitHubError as e:
            _check_failed(task, row, f"대체된 PR을 닫지 못함 ({type(e).__name__})")
            return False
        _upd(task["id"], pr_state="closed")
        _close_review(task["id"], "closed")
        _ev("pr_closed", "info", task, f"{t['pr_url']}로 대체되어 PR을 닫음")
        return True
    return False


def _landed_fix_tasks(row: dict, ref: tuple[str, int]) -> list[dict]:
    """Done fix tasks (fix_pr = this PR) whose change reached the PR branch: their fix PR is merged, or they pushed
    straight to the branch (no PR of their own). A fix PR still open or closed unmerged does not count."""
    conn = db.connect()
    try:
        cand = [dict(r) for r in conn.execute(
            "SELECT * FROM tasks WHERE fix_pr IS NOT NULL AND status = 'done' AND id != ?", (row["task_id"],))]
    finally:
        conn.close()
    out = []
    for t in cand:
        if not _fixes_pr(t, row["pr_url"]):
            continue
        if t.get("pr_url") and t["pr_url"] != row["pr_url"]:
            fix_ref = github.parse_pr_url(t["pr_url"])
            if not fix_ref:
                continue
            try:
                fix_pr = github.get_pr(*fix_ref)
            except github.GitHubError:
                continue
            if not fix_pr["merged"]:
                continue
            t = {**t, "fix_base": fix_pr.get("base_ref")}
        out.append(t)
    return out


def _review_after_fix(task: dict, row: dict, ref: tuple[str, int], pr: dict) -> bool:
    """A fix task landed on this open parent PR: send the parent to Lucy again once its CI is done.

    One event per fix task (the event id has the fix task id). CI still running: do nothing now, the next tick
    asks again. The merge itself stays with Lucy and the merge rules. Return True when a fix landed (handled)."""
    if row.get("stage") != "review" or not row.get("job_id"):
        return False
    todo = [t for t in _landed_fix_tasks(row, ref)
            if db.get_lucy_event(lucy_webhook.job_event_id(task["id"], f"{row['job_id']}+fix:{t['id']}", "needs_review")) is None]
    if not todo:
        return False
    fix = todo[0]
    policy = get_policy(ref[0])
    ci = None
    if policy["has_ci"]:
        try:
            runs = github.check_runs(ref[0], pr["head_sha"])
        except github.GitHubError:
            return True  # try again next tick
        if not runs or any(r["status"] != "completed" for r in runs):
            _upd(task["id"], ci_result=None)  # CI still running: wait, keep the event for later
            return True
        ci = "red" if any(r["conclusion"] not in GOOD_CONCLUSIONS for r in runs) else "green"
        _upd(task["id"], ci_result=ci)
    if ci == "red":
        return False  # still red: the stall rule makes another fix task when it blocks others
    detail = f"fix task {fix['id']} landed on this PR; CI " + ("green" if ci else "not used") + ": check it again and merge by the rules"
    lucy_webhook.notify(task, f"{row['job_id']}+fix:{fix['id']}", row.get("test_summary") or "",
                        event_type="needs_review", detail=detail)
    _ev("other", "info", task, f"고치는 작업 {fix['id']}이 PR에 들어가 루시에게 다시 검토를 요청함")
    return True


def _check_failed(task: dict, row: dict, why: str) -> None:
    note = f"{CHECK_FAIL}: {why}"
    if row.get("note") == note:
        return  # already recorded: one event, not one per tick
    _upd(task["id"], note=note)
    _ev("pr_check", "fail", task, f"{note} · {row.get('pr_url') or 'PR 주소 없음'}")
    log.warning("task %s: %s", task["id"], note)


def blocked_by(task_id: str) -> list[dict]:
    """Tasks that wait for the repo lock held by this task."""
    out = []
    for lane in db.LANES:
        for t in db.list_tasks(lane):
            if t["dispatch_status"] == "waiting_repo" and t["id"] != task_id and t["status"] not in ("closed", "archived"):
                w = repo_wait(t)
                if w and w["task_id"] == task_id:
                    out.append(t)
    return out


def _head_mark(sha: str | None) -> str:
    return f"head: {sha}" if sha else ""


def _open_fix_task(pr_url: str, head_sha: str | None = None) -> bool:
    """True while a fix task for this PR is still to run, or one already ran on this head commit.

    A done fix task whose change did not reach the PR leaves the head (and the red CI) as it was:
    one more fix task would hit the same wall. A new head commit allows a new fix task."""
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM tasks WHERE fix_pr = ? AND status NOT IN ('closed', 'archived', 'done')",
                        (pr_url,)).fetchone():
            return True
        mark = _head_mark(head_sha)
        return bool(mark) and conn.execute(
            "SELECT 1 FROM tasks WHERE fix_pr = ? AND status = 'done' AND instr(body, ?) > 0",
            (pr_url, mark)).fetchone() is not None
    finally:
        conn.close()


def _fix_task_count(pr_url: str) -> int:
    conn = db.connect()
    try:
        return conn.execute("SELECT COUNT(*) FROM tasks WHERE fix_pr = ? AND status != 'archived'", (pr_url,)).fetchone()[0]
    finally:
        conn.close()


def _review_stall(task: dict, row: dict, ref: tuple[str, int], pr: dict) -> None:
    hours = _age(row["stage_since"]) / 3600
    if hours < CI_FIX_AFTER_HOURS:
        return
    waiting = blocked_by(task["id"])
    if not waiting:
        return  # it blocks nobody: leave it to Lucy and the owner
    if row.get("ci_result") in ("red", "timeout") and not _open_fix_task(row["pr_url"], pr.get("head_sha")):
        try:
            runs = github.check_runs(ref[0], pr["head_sha"])
        except github.GitHubError:
            runs = None
        red = [r["name"] for r in runs or [] if r["status"] == "completed" and r["conclusion"] not in GOOD_CONCLUSIONS]
        if red and _fix_task_count(row["pr_url"]) >= MAX_CI_FIX_TASKS:
            job = f"{row.get('job_id') or task['id']}+ci-stuck"
            if db.get_lucy_event(lucy_webhook.job_event_id(task["id"], job, "ci_stuck")) is None:
                lucy_webhook.notify(task, job, row.get("test_summary") or "", event_type="ci_stuck", rules=["ci_red"],
                                    detail=f"{MAX_CI_FIX_TASKS} fix tasks did not make CI green and the PR blocks"
                                           f" {len(waiting)} task(s): fix it by hand or close the PR")
                _ev("other", "info", task, f"고치는 작업 {MAX_CI_FIX_TASKS}번에도 CI 실패: 루시에게 알림")
        elif red:
            new = _make_ci_fix_task(task, row, pr.get("head_ref"), red, pr.get("head_sha"))
            _ev("task_created", "info", task, f"CI 실패 PR이 {len(waiting)}개 작업을 막아 고치는 작업을 만듦: {new['id']}")
            from . import tachikoma

            tachikoma.kick()
    if pr["mergeable_state"] == "dirty" and row.get("job_id") and hours >= CONFLICT_WAKE_AFTER_HOURS:
        job = f"{row['job_id']}+conflict"
        if db.get_lucy_event(lucy_webhook.job_event_id(task["id"], job, "conflict")) is None:
            lucy_webhook.notify(task, job, row.get("test_summary") or "", event_type="conflict", rules=["review_conflict"],
                                detail=f"open PR has a merge conflict and blocks {len(waiting)} task(s) of the same repo:"
                                       " resolve it on the same branch, or close it if it was replaced")
            _ev("other", "info", task, f"충돌 난 PR이 {len(waiting)}개 작업을 막아 루시에게 알림")
    if hours >= STALL_ALERT_HOURS:
        from . import telegram

        titles = ", ".join(t["title"][:30] for t in waiting[:3]) + (" 외" if len(waiting) > 3 else "")
        telegram.send(f"[FIXER] PR 확인이 {int(hours)}시간째 멈춰 같은 저장소 작업 {len(waiting)}개가 기다립니다\n"
                      f"PR: {row['pr_url']}\n작업: {task['title'][:60]}\n기다리는 작업: {titles}",
                      alert_key=f"review-stall:{task['id']}")


def _make_ci_fix_task(task: dict, row: dict, branch: str | None, red: list, head_sha: str | None = None) -> dict:
    """One task that makes the red CI of this PR green on the same branch (it skips the repo wait: fix_pr)."""
    branch = branch or task.get("job_branch") or ""
    checks = ", ".join(str(n) for n in red)[:200]
    prompt = (f"# Task: [CI 수정] {task['title']} ({task['repo']})\n\n"
              f"PR {row['pr_url']} has failing CI checks: {checks}. Check out the same branch `{branch}`."
              " Read the failing logs. Fix the cause in the code or in a test that checks old behavior."
              " Do not skip, delete, or weaken a test to make it pass. Run all tests and push to that same branch."
              " Do not open a new PR; the existing PR is updated by the push.")
    log_text = github.failed_log(task["repo"], head_sha) if head_sha else ""
    if log_text:
        prompt += f"\n\n## Failing CI log (from FIXER, you may not reach it yourself)\n```\n{log_text}\n```"
    new = db.create_task(task["lane"], f"[CI 수정] {task['title']}"[:200], body=f"원래 작업: {task['id']}\n{_head_mark(head_sha)}".strip(),
                         triage="now", repo=task["repo"], prompt=prompt, timeout_min=task.get("timeout_min"),
                         base=branch if branch and db._BASE.match(branch) else None, fix_pr=row["pr_url"])
    now = db._now()
    with db.immediate() as conn:
        conn.execute(
            "INSERT INTO task_pipeline (task_id, repo, pr_url, stage, note, stage_since, created_at, updated_at)"
            " VALUES (?, ?, ?, 'pending', 'ci_fix', ?, ?, ?)", (new["id"], task["repo"], row["pr_url"], now, now, now))
    log.info("task %s: red CI blocks the repo, fix task %s created", task["id"], new["id"])
    return new


def _ci_wait(task: dict, row: dict) -> None:
    tid = task["id"]
    repo, number = github.parse_pr_url(row["pr_url"])  # type: ignore[misc]
    policy = get_policy(repo)
    try:
        pr = github.get_pr(repo, number)
    except github.GitHubError as e:
        if _age(row["stage_since"]) > _timeout_seconds():
            wake(tid, "ci_failed", ["github_unreachable"], str(e))
        return
    if pr["merged"] or pr["state"] == "closed":
        _stage(tid, "closed", pr_state="merged" if pr["merged"] else "closed")
        if not pr["merged"]:
            _ev("pr_closed", "info", task, "PR was closed without a merge")
        return
    if pr["mergeable_state"] == "dirty":
        _conflict(task, row, pr)
        return
    runs: list[dict] | None = None
    if policy["has_ci"]:
        try:
            runs = github.check_runs(repo, pr["head_sha"])
        except github.GitHubError:
            return
        if not runs or any(r["status"] != "completed" for r in runs):
            if _age(row["stage_since"]) > _timeout_seconds():
                _upd(tid, ci_result="timeout")
                _ev("ci", "fail", task, "CI did not finish in time")
                wake(tid, "ci_failed", ["ci_timeout"], "CI timed out")
            return
        red = [r["name"] for r in runs if r["conclusion"] not in GOOD_CONCLUSIONS]
        if red:
            _upd(tid, ci_result="red")
            _ev("ci", "fail", task, "CI red: " + ", ".join(str(n) for n in red)[:200])
            wake(tid, "ci_failed", ["ci_not_green"], "red checks: " + ", ".join(str(n) for n in red)[:200])
            return
        _upd(tid, ci_result="green")
        _ev("ci", "ok", task, f"PR CI green ({len(runs)} checks)")
    if pr["mergeable_state"] in (None, "unknown") and _age(row["stage_since"]) <= _timeout_seconds():
        return  # GitHub is still computing mergeable_state
    try:
        diff = github.pr_diff(repo, number)
    except github.GitHubError:
        diff = None
    rules = check_rules(get_row(tid) or row, policy, pr, diff,
                        runs if policy["has_ci"] else None, len(db.job_questions(tid, row["job_id"])))
    if rules:
        wake(tid, "needs_review", rules, "auto merge rules failed: " + ", ".join(rules)[:300])
        return
    _merge(task, row, policy, repo, number, pr)


def _merge(task: dict, row: dict, policy: dict, repo: str, number: int, pr: dict) -> None:
    tid = task["id"]
    try:
        sha = github.merge_pr(repo, number, pr["head_sha"])
    except github.GitHubError as e:
        if e.code in (405, 409):
            try:
                again = github.get_pr(repo, number)
            except github.GitHubError:
                again = pr
            if again["mergeable_state"] == "dirty":
                _conflict(task, row, again)
                return
        _upd(tid, merge_result="failed")
        wake(tid, "needs_review", ["merge_failed"], str(e))
        return
    _upd(tid, merge_result="merged", merge_sha=sha, pr_state="merged")
    _close_review(tid, "merged")
    _ev("pr_merged", "ok", task, "squash merged by FIXER")
    _start_deploy(task, policy)


def _extra_prs(task: dict) -> list[tuple[str, int]] | None:
    """(repo, number) of each extra repo's PR. None when an extra repo has no readable PR (it changed nothing)."""
    if db.extra_repo_list(task) and not task.get("extra_prs"):
        return None  # no PR list from the runner: a person checks the other repos on GitHub
    out = []
    for x in task.get("extra_prs") or []:
        ref = github.parse_pr_url(x.get("pr_url") or "")
        if not ref:
            return None
        out.append(ref)
    return out


def can_approve(task: dict | None, row: dict | None) -> bool:
    """The owner may merge by hand: the pipeline waits in review with an open PR and GitHub is on.
    A multi-repo task needs a readable PR list (extra repos that changed nothing have no PR and are skipped)."""
    return bool(task and row and row["stage"] == "review" and row["pr_state"] == "open" and row["pr_url"]
                and github.enabled() and _extra_prs(task) is not None)


def _pr_blocker(repo: str, number: int, pr: dict) -> str | None:
    """Why this PR must not be merged now (Korean), or None. A merged PR is fine (nothing to do)."""
    if pr["merged"]:
        return None
    if pr["state"] == "closed":
        return f"{repo}#{number}: PR이 병합 없이 닫혔습니다."
    if pr["mergeable_state"] == "dirty":
        return f"{repo}#{number}: PR에 충돌이 있어 병합할 수 없습니다."
    if get_policy(repo)["has_ci"]:
        try:
            runs = github.check_runs(repo, pr["head_sha"])
        except github.GitHubError as e:
            return f"{repo}#{number}: CI 결과를 읽지 못했습니다: {e}"
        if any(r["status"] != "completed" for r in runs):
            return f"{repo}#{number}: CI가 아직 돌고 있습니다. 끝난 뒤 다시 누르세요."
        if any(r["conclusion"] not in GOOD_CONCLUSIONS for r in runs):
            return f"{repo}#{number}: CI가 실패한 PR은 병합하지 않습니다."
    return None


def approve_merge(task_id: str) -> tuple[bool, str]:
    """The owner approves PRs the rules held back (risky file, auto merge off, multi-repo, ...).
    Every PR is checked first (open or merged, no conflict, CI green); nothing merges if one fails.
    Order: the extra repos' PRs, then the main PR (deploy and main CI follow for the main repo as usual).
    Return (ok, Korean message)."""
    with _lock:
        task, row = db.get_task(task_id), get_row(task_id)
        if not can_approve(task, row):
            return False, "병합 승인은 검토 대기 중인 열린 PR에만 할 수 있습니다."
        ref = github.parse_pr_url(row["pr_url"])  # type: ignore[index]
        if not ref:
            return False, "PR 주소를 읽지 못했습니다."
        repo, number = ref
        extras = _extra_prs(task) or []  # type: ignore[arg-type]
        prs: dict[tuple[str, int], dict] = {}
        for r, n in extras + [(repo, number)]:
            try:
                prs[(r, n)] = github.get_pr(r, n)
            except github.GitHubError as e:
                return False, f"GitHub에서 {r}#{n}을 읽지 못했습니다: {e}"
        main = prs[(repo, number)]
        if main["merged"] or main["state"] == "closed":
            _upd(task_id, pr_state="merged" if main["merged"] else "closed")
            return False, "PR이 이미 병합되었거나 닫혔습니다."
        for (r, n), pr in prs.items():
            why = _pr_blocker(r, n, pr)
            if why:
                return False, why if extras else why.split(": ", 1)[1]
        held = (row["note"] or "-")[:150]  # type: ignore[index]
        _ev("other", "info", task, f"owner approved merge (held: {held})")
        for (r, n), pr in prs.items():  # the owner approved: a draft becomes a normal PR (GitHub merges no draft)
            if pr.get("draft") and not pr["merged"]:
                try:
                    github.mark_ready(pr["node_id"])
                except github.GitHubError as e:
                    return False, f"{r}#{n} 초안 PR을 일반 PR로 바꾸지 못했습니다: {e}"
                _ev("other", "info", task, f"{r}#{n} draft marked ready by owner approval")
        for r, n in extras:  # the other repos first: the main repo usually calls what they add
            pr = prs[(r, n)]
            if pr["merged"]:
                continue
            try:
                github.merge_pr(r, n, pr["head_sha"])
            except github.GitHubError as e:
                _ev("pr_merged", "fail", task, f"{r}#{n} merge failed: {e}")
                return False, f"{r}#{n} 병합에 실패해 멈췄습니다(앞선 저장소는 이미 병합됨): {e}"
            _ev("pr_merged", "ok", task, f"{r}#{n} squash merged by owner approval")
        policy = get_policy(repo)
        _merge(task, row, policy, repo, number, main)  # type: ignore[arg-type]
        after = get_row(task_id) or {}
        if after.get("merge_result") == "merged":
            return True, "병합했습니다." + (f" (저장소 {len(extras) + 1}곳)" if extras else "")
        return False, "병합하지 못했습니다: " + str(after.get("note") or "")[:200]


def _start_deploy(task: dict, policy: dict) -> None:
    tid = task["id"]
    if not policy["deploy_task"] or not nas_runner.enabled():
        _upd(tid, deploy_result="skipped")
        _start_main_ci(task, policy)
        return
    try:
        run = nas_runner.start(policy["deploy_task"])
    except nas_runner.RunnerError as e:
        _upd(tid, deploy_result="failed")
        _ev("deploy", "fail", task, f"{policy['deploy_task']}: {e}")
        wake(tid, "deploy_failed", ["deploy_failed"], str(e))
        return
    _stage(tid, "deploy_wait", deploy_run=run)


def _deploy_wait(task: dict, row: dict) -> None:
    tid, policy = task["id"], get_policy(task["repo"] or "")
    try:
        state, note = nas_runner.status(row["deploy_run"])
    except nas_runner.RunnerError:
        state, note = "running", ""
    if state == "running":
        if _age(row["stage_since"]) > 2 * _timeout_seconds():
            _upd(tid, deploy_result="timeout")
            _ev("deploy", "fail", task, f"{policy['deploy_task']} timed out")
            wake(tid, "deploy_failed", ["deploy_timeout"], "deploy timed out")
        return
    if state == "failed":
        _upd(tid, deploy_result="failed")
        _ev("deploy", "fail", task, f"{policy['deploy_task']} failed: {note}")
        wake(tid, "deploy_failed", ["deploy_failed"], note)
        return
    _upd(tid, deploy_result="ok")
    _ev("deploy", "ok", task, f"{policy['deploy_task']} done")
    _start_main_ci(task, policy)


def _start_main_ci(task: dict, policy: dict) -> None:
    tid = task["id"]
    if not policy["has_ci"]:
        _stage(tid, "done", main_ci_result="skipped")
        _finish()
        return
    _stage(tid, "mainci_wait")
    _mainci_wait(task, get_row(tid))  # type: ignore[arg-type]


def _mainci_wait(task: dict, row: dict) -> None:
    tid = task["id"]
    repo = task["repo"]
    sha = row.get("merge_sha")
    if not sha:
        _stage(tid, "done", main_ci_result="skipped")
        _finish()
        return
    try:
        runs = github.check_runs(repo, sha)
    except github.GitHubError:
        runs = []
    if not runs or any(r["status"] != "completed" for r in runs):
        if _age(row["stage_since"]) > _timeout_seconds():
            _upd(tid, main_ci_result="timeout")
            _ev("ci", "fail", task, "main CI did not finish in time")
            wake(tid, "main_ci_red", ["main_ci_timeout"], "main CI timed out")
        return
    red = [r["name"] for r in runs if r["conclusion"] not in GOOD_CONCLUSIONS]
    if red:
        _upd(tid, main_ci_result="red")
        _ev("ci", "fail", task, "main CI red: " + ", ".join(str(n) for n in red)[:200])
        wake(tid, "main_ci_red", ["main_ci_red"], "red checks: " + ", ".join(str(n) for n in red)[:200])
        return
    _stage(tid, "done", main_ci_result="green")
    _ev("ci", "ok", task, "main CI green")
    _finish()


def _finish() -> None:
    from . import tachikoma

    tachikoma.kick()


def close_landed_pr_questions() -> int:
    """Close open questions whose PR is merged or closed on GitHub (also PRs outside the pipeline). No Lucy wake."""
    n = 0
    conn = db.connect()
    try:
        rows = conn.execute("SELECT DISTINCT task_id, pr_url FROM questions WHERE status = 'open'"
                            " AND pr_url IS NOT NULL AND pr_url != ''").fetchall()
    finally:
        conn.close()
    for r in rows:
        ref = github.parse_pr_url(r["pr_url"])
        if not ref:
            continue
        try:
            pr = github.get_pr(*ref)
        except github.GitHubError:
            continue
        if pr["merged"] or pr["state"] == "closed":
            n += db.close_pr_questions(r["task_id"] or "", [r["pr_url"]],
                                       "(자동으로 닫힘) PR " + ("merged" if pr["merged"] else "closed"))
    return n


def process_all() -> int:
    """Scheduler tick: advance every open pipeline row. Return how many rows were looked at."""
    if not github.enabled():
        return 0
    try:
        close_landed_pr_questions()
    except Exception as e:  # noqa: BLE001
        log.warning("PR question close pass failed: %s", type(e).__name__)
    conn = db.connect()
    try:
        ids = [r[0] for r in conn.execute(
            "SELECT task_id FROM task_pipeline WHERE stage IN ('ci_wait', 'deploy_wait', 'mainci_wait')"
            " OR (stage = 'review' AND pr_state = 'open')")]
    finally:
        conn.close()
    before = {i: (get_row(i) or {}).get("pr_state") for i in ids}
    for i in ids:
        advance(i)
    if any((get_row(i) or {}).get("pr_state") != before[i] for i in ids):
        _finish()
    return len(ids)
