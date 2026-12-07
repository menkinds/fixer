"""Auto merge pipeline. After a job opens a PR, FIXER waits for CI, squash merges, deploys and checks main CI.

Lucy is woken (job_ended webhook with an event_type) only for exceptions.
Every FIXER action writes one event (actor tachikoma) with the Telegram line and the 문서함 entry.
Off unless FIXER_GITHUB_TOKEN is set: then every ended job wakes Lucy like before.
"""

import fnmatch
import os
import re
import threading
import uuid

from . import db, events, github, lucy_webhook, nas_runner
from .config import load_settings
from .logging_setup import get_logger

log = get_logger("fixer.automerge")

ACTOR = "tachikoma"
DEFAULT_ON = {"menkinds/fixer": "bot-update-fixer", "menkinds/parts": "bot-update-parts"}
NO_CI_DEFAULT = {"menkinds/parts", "menkinds/studios"}
ACTIVE = ("ci_wait", "deploy_wait", "mainci_wait")
GOOD_CONCLUSIONS = ("success", "neutral", "skipped")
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


def _ci(repo: str, mode: str, fallback: bool) -> tuple[bool, bool | None]:
    """(has_ci, detected). auto uses the GitHub answer; when GitHub cannot tell, the fallback."""
    detected = github.has_pr_ci(repo) if mode == "auto" else None
    if mode == "on":
        return True, detected
    if mode == "off":
        return False, detected
    return (fallback if detected is None else detected), detected


def default_policy(repo: str) -> dict:
    has_ci, detected = _ci(repo, "auto", repo not in NO_CI_DEFAULT)
    return {"repo": repo, "auto_merge": repo in DEFAULT_ON, "deploy_task": DEFAULT_ON.get(repo, ""),
            "has_ci": has_ci, "ci_mode": "auto", "ci_detected": detected, "saved": False}


def get_policy(repo: str) -> dict:
    _ensure_ci_mode()
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM repo_policy WHERE repo = ?", (repo,)).fetchone()
    finally:
        conn.close()
    if r is None:
        return default_policy(repo)
    mode = r["ci_mode"] if r["ci_mode"] in CI_MODES else "auto"
    has_ci, detected = _ci(repo, mode, bool(r["has_ci"]))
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


def known_repos() -> list[str]:
    conn = db.connect()
    try:
        saved = [r[0] for r in conn.execute("SELECT repo FROM repo_policy")]
        used = [r[0] for r in conn.execute("SELECT DISTINCT repo FROM tasks WHERE repo IS NOT NULL AND repo != ''")]
    finally:
        conn.close()
    env = [x.strip() for x in load_settings().values["FIXER_REPOS"].split(",") if x.strip()]
    return sorted(set(saved) | set(used) | set(DEFAULT_ON) | set(env) | set(github.list_repos()))


def page_policies(page=1) -> tuple[list[dict], int]:
    """All repos (saved, used, default), 100 per page. Return (rows, total)."""
    from . import paging

    repos = known_repos()
    _, _, offset = paging.clamp(page, len(repos))
    return [get_policy(r) for r in repos[offset:offset + paging.PAGE_SIZE]], len(repos)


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
    repo = task.get("repo")
    if not repo:
        return None
    conn = db.connect()
    try:
        r = conn.execute(
            "SELECT title FROM tasks WHERE repo = ? AND id != ? AND (status = 'running'"
            " OR dispatch_status = 'sending') LIMIT 1", (repo, task["id"])).fetchone()
        if r:
            return f"같은 저장소({repo})에서 다른 작업이 실행 중이라 기다립니다: {r['title'][:60]}"
        stages = ACTIVE + (("review",) if github.enabled() else ())
        r = conn.execute(
            "SELECT t.title FROM task_pipeline p JOIN tasks t ON t.id = p.task_id WHERE p.repo = ? AND p.task_id != ?"
            f" AND p.stage IN ({','.join('?' * len(stages))}) AND (p.stage != 'review' OR p.pr_state = 'open')"
            " AND t.status NOT IN ('closed', 'archived') LIMIT 1", (repo, task["id"], *stages)).fetchone()
    finally:
        conn.close()
    if r:
        return f"같은 저장소({repo})의 PR이 아직 열려 있어 기다립니다: {r['title'][:60]}"
    return None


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


def _ev(kind: str, result: str, task: dict, note: str) -> None:
    events.record(kind, result, actor=ACTOR, task_id=task["id"], repo=task["repo"], pr=task.get("pr_url"), note=note)


# ---- job end entry point -------------------------------------------------------------


def on_job_end(task: dict, outcome: str, summary: str, full_text: str = "") -> None:
    """Called when a hook job ended. outcome: questions | done | failed | retry. Never raises into the scheduler."""
    job_id = task.get("job_id") or ""
    if outcome == "questions" or task["status"] == "needs_answer":
        if task.get("pr_url"):
            _open_row(task, job_id, full_text or summary)
        lucy_webhook.notify(task, job_id, summary, event_type="questions")
        return
    if outcome != "done" or not task.get("pr_url") or not github.parse_pr_url(task["pr_url"]):
        # a failed job, or a job without a PR: nothing to merge
        lucy_webhook.notify(task, job_id, summary, event_type="needs_review",
                            detail=None if outcome == "done" else f"job {outcome}")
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
    prompt = (f"PR {row['pr_url']} has a merge conflict with main. Merge origin/main into the same branch"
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
    """Lucy-owned PRs: learn when they are merged or closed so the repo lock opens."""
    if row["pr_state"] != "open" or not github.enabled():
        return
    ref = github.parse_pr_url(row["pr_url"])
    if ref:
        try:
            pr = github.get_pr(*ref)
        except github.GitHubError:
            return
        if pr["merged"]:
            _upd(task["id"], pr_state="merged")
        elif pr["state"] == "closed":
            _upd(task["id"], pr_state="closed")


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
    _ev("pr_merged", "ok", task, "squash merged by FIXER")
    _start_deploy(task, policy)


def can_approve(task: dict | None, row: dict | None) -> bool:
    """The owner may merge by hand: the pipeline waits in review with an open PR, single repo, GitHub on."""
    return bool(task and row and row["stage"] == "review" and row["pr_state"] == "open" and row["pr_url"]
                and github.enabled() and not db.extra_repo_list(task))


def approve_merge(task_id: str) -> tuple[bool, str]:
    """The owner approves a PR the rules held back (risky file, auto merge off, ...). Merge it, then deploy and
    run main CI as usual. Still refused: a closed PR, a conflict, CI red or running. Return (ok, Korean message)."""
    with _lock:
        task, row = db.get_task(task_id), get_row(task_id)
        if not can_approve(task, row):
            return False, "병합 승인은 검토 대기 중인 열린 PR(저장소 하나)에만 할 수 있습니다."
        ref = github.parse_pr_url(row["pr_url"])  # type: ignore[index]
        if not ref:
            return False, "PR 주소를 읽지 못했습니다."
        repo, number = ref
        try:
            pr = github.get_pr(repo, number)
        except github.GitHubError as e:
            return False, f"GitHub에서 PR을 읽지 못했습니다: {e}"
        if pr["merged"] or pr["state"] == "closed":
            _upd(task_id, pr_state="merged" if pr["merged"] else "closed")
            return False, "PR이 이미 병합되었거나 닫혔습니다."
        if pr["mergeable_state"] == "dirty":
            return False, "PR에 충돌이 있어 병합할 수 없습니다."
        policy = get_policy(repo)
        if policy["has_ci"]:
            try:
                runs = github.check_runs(repo, pr["head_sha"])
            except github.GitHubError as e:
                return False, f"CI 결과를 읽지 못했습니다: {e}"
            if any(r["status"] != "completed" for r in runs):
                return False, "CI가 아직 돌고 있습니다. 끝난 뒤 다시 누르세요."
            if any(r["conclusion"] not in GOOD_CONCLUSIONS for r in runs):
                return False, "CI가 실패한 PR은 병합하지 않습니다."
        _ev("other", "info", task, f"owner approved merge (held: {(row['note'] or '-')[:150]})")  # type: ignore[index]
        _merge(task, row, policy, repo, number, pr)  # type: ignore[arg-type]
        after = get_row(task_id) or {}
        if after.get("merge_result") == "merged":
            return True, "병합했습니다."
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


def process_all() -> int:
    """Scheduler tick: advance every open pipeline row. Return how many rows were looked at."""
    if not github.enabled():
        return 0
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
