import dataclasses  # noqa: F401
import json
import sqlite3

import pytest

from app import automerge, db, events, github, lucy_webhook, nas_runner, tachikoma
from tests.test_mcp_dispatch import client, env, hook, make, row  # noqa: F401

PR = "https://github.com/menkinds/fixer/pull/9"
GREEN = [{"name": "test", "status": "completed", "conclusion": "success"}]
CLEAN_DIFF = "diff --git a/app/x.py b/app/x.py\n+++ b/app/x.py\n+x = 1\n"


class Fake:
    """Mocks GitHub, nas-runner and the Lucy webhook."""

    def __init__(self, mp):
        self.pr = {"state": "open", "merged": False, "mergeable_state": "clean", "head_sha": "abc", "head_ref": "claude/x"}
        self.runs = {"abc": list(GREEN), "mergesha": list(GREEN)}
        self.diff = CLEAN_DIFF
        self.merged: list = []
        self.deploys: list = []
        self.deploy_state = ("done", "ok")
        self.wakes: list[dict] = []
        mp.setenv("FIXER_GITHUB_TOKEN", "fake-gh")
        mp.setenv("FIXER_NAS_RUNNER_URL", "http://runner")
        mp.setenv("FIXER_NAS_RUNNER_TOKEN", "fake-nr")
        mp.setattr(github, "get_pr", lambda r, n: dict(self.pr))
        mp.setattr(github, "pr_diff", lambda r, n: self.diff)
        mp.setattr(github, "check_runs", lambda r, sha: list(self.runs.get(sha, [])))
        mp.setattr(github, "merge_pr", self.merge)
        self.repos: list[str] = []
        mp.setattr(github, "list_repos", lambda: list(self.repos))
        self.ci: dict[str, bool | None] = {}
        mp.setattr(github, "has_pr_ci", lambda r: self.ci.get(r))
        mp.setattr(nas_runner, "start", lambda name: self.deploys.append(name) or "run1")
        mp.setattr(nas_runner, "status", lambda rid: self.deploy_state)
        mp.setattr(lucy_webhook, "notify", lambda task, job_id, summary, **kw: self.wakes.append(
            {"task": task["id"], "job": job_id, **kw}) or True)

    def merge(self, repo, n, sha):
        self.merged.append((repo, n, sha))
        return "mergesha"


@pytest.fixture
def fake(monkeypatch, env):  # noqa: F811
    return Fake(monkeypatch)


def task_with_pr(client, repo="menkinds/fixer", summary="10 passed, 0 failed", pr=PR, job="j1"):  # noqa: F811
    tid = make(client, repo=repo)
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='done', pr_url=?, job_id=? WHERE id=?", (pr, job, tid))
    return db.get_task(tid), summary


def end(client, fake, **kw):  # noqa: F811
    task, summary = task_with_pr(client, **kw)
    automerge.on_job_end(task, "done", summary, summary)
    return task["id"]


def evs(tid):
    return [(e["kind"], e["result"], e["actor"]) for e in reversed(events.list_events(tid))]


def test_happy_path_merges_deploys_logs_and_never_wakes(client, fake):
    tid = end(client, fake)
    assert fake.merged == [("menkinds/fixer", 9, "abc")]
    assert fake.deploys == ["bot-update-fixer"]
    assert automerge.advance(tid) == "done"  # deploy done, main CI green
    assert fake.wakes == []
    assert evs(tid) == [("ci", "ok", "tachikoma"), ("pr_merged", "ok", "tachikoma"), ("deploy", "ok", "tachikoma"),
                        ("ci", "ok", "tachikoma")]
    r = automerge.get_row(tid)
    assert (r["merge_result"], r["deploy_result"], r["main_ci_result"]) == ("merged", "ok", "green")


def test_events_go_to_archive_not_telegram(client, fake, monkeypatch):
    sent = []
    monkeypatch.setattr(events.telegram, "send", lambda t: sent.append(t))
    tid = end(client, fake)
    assert not any("pr_merged" in s for s in sent)  # only ask_owner goes to Telegram
    assert len([e for e in events.list_events(tid) if e["kind"] == "pr_merged"]) == 1  # one event per action
    automerge.advance(tid)
    assert len([e for e in events.list_events(tid) if e["kind"] == "pr_merged"]) == 1


def test_auto_merge_off_wakes_needs_review(client, fake):
    tid = end(client, fake, repo="menkinds/other")
    assert fake.merged == []
    assert [(w["event_type"], w["rules"]) for w in fake.wakes] == [("needs_review", ["auto_merge_off"])]
    assert fake.wakes[0]["task"] == tid


def test_policy_default_and_edit(client, fake):
    assert automerge.get_policy("menkinds/parts")["auto_merge"] and not automerge.get_policy("menkinds/parts")["has_ci"]
    assert not automerge.get_policy("menkinds/other")["auto_merge"]
    automerge.set_policy("menkinds/other", True, "bot-update-other", True)
    assert automerge.get_policy("menkinds/other")["deploy_task"] == "bot-update-other"
    r = client.post("/repos", data={"repo": "menkinds/other", "deploy_task": "x"}, follow_redirects=False)
    assert r.status_code == 303 and not automerge.get_policy("menkinds/other")["auto_merge"]
    assert "menkinds/other" in client.get("/repos").text


@pytest.mark.parametrize("name,setup,rule", [
    ("ci red", lambda f: f.runs.update(abc=[{"name": "t", "status": "completed", "conclusion": "failure"}]), None),
    ("not clean", lambda f: f.pr.update(mergeable_state="blocked"), "mergeable_state_blocked"),
    ("dockerfile", lambda f: setattr(f, "diff", "diff --git a/Dockerfile b/Dockerfile\n+RUN x\n"), "high_risk_file:Dockerfile"),
    ("compose", lambda f: setattr(f, "diff", "diff --git a/synology/docker-compose.yml b/synology/docker-compose.yml\n+a\n"),
     "high_risk_file:synology/docker-compose.yml"),
    ("env file", lambda f: setattr(f, "diff", "diff --git a/.env.example b/.env.example\n+A=1\n"), "high_risk_file:.env.example"),
    ("workflow", lambda f: setattr(f, "diff", "diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml\n+a\n"),
     "high_risk_file:.github/workflows/ci.yml"),
    ("auth path", lambda f: setattr(f, "diff", "diff --git a/app/auth.py b/app/auth.py\n+a\n"), "high_risk_file:app/auth.py"),
    ("drop migration", lambda f: setattr(f, "diff", "diff --git a/db/migrations/1.sql b/db/migrations/1.sql\n+DROP TABLE x;\n"),
     "destructive_migration:db/migrations/1.sql"),
    ("chmod", lambda f: setattr(f, "diff", "diff --git a/run.sh b/run.sh\n+chmod 777 /x\n"), "adds_chmod_chown"),
    ("chown", lambda f: setattr(f, "diff", "diff --git a/run.sh b/run.sh\n+chown a /x\n"), "adds_chmod_chown"),
    ("docker sock", lambda f: setattr(f, "diff", "diff --git a/a.yml b/a.yml\n+  - /var/run/docker.sock:/s\n"), "adds_docker_sock"),
])
def test_each_rule_blocks_merge(client, fake, name, setup, rule):
    setup(fake)
    tid = end(client, fake)
    assert fake.merged == [], name
    assert len(fake.wakes) == 1
    w = fake.wakes[0]
    assert w["event_type"] == ("ci_failed" if rule is None else "needs_review")
    assert rule is None or rule in w["rules"]
    assert db.get_task(tid)["status"] == "done"


def test_open_questions_block_merge():
    row = {"test_summary": ""}
    pol = {"has_ci": True}
    assert "open_questions" in automerge.check_rules(row, pol, {"mergeable_state": "clean"}, CLEAN_DIFF, GREEN, 1)
    assert automerge.check_rules(row, pol, {"mergeable_state": "clean"}, CLEAN_DIFF, GREEN, 0) == []


def test_job_with_questions_wakes_questions_and_does_not_merge(client, fake):
    task, s = task_with_pr(client)
    automerge.on_job_end(task, "questions", s, s)
    assert fake.merged == [] and [w["event_type"] for w in fake.wakes] == ["questions"]


def test_no_ci_repo_uses_test_summary(client, fake):
    automerge.set_policy("menkinds/studios", True, "", False)
    tid = end(client, fake, repo="menkinds/studios", summary="12 passed, 0 failed", pr="https://github.com/menkinds/studios/pull/3")
    assert fake.merged and fake.wakes == [] and automerge.get_row(tid)["stage"] == "done"
    fake.merged.clear()
    end(client, fake, repo="menkinds/studios", summary="12 passed, 2 failed", pr="https://github.com/menkinds/studios/pull/4")
    assert fake.merged == [] and fake.wakes[-1]["rules"] == ["no_ci_test_summary_not_zero_failed"]
    end(client, fake, repo="menkinds/studios", summary="all good", pr="https://github.com/menkinds/studios/pull/5")
    assert fake.merged == []


def test_ci_pending_waits_then_times_out(client, fake, monkeypatch):
    fake.runs["abc"] = [{"name": "t", "status": "in_progress", "conclusion": None}]
    tid = end(client, fake)
    assert fake.merged == [] and fake.wakes == [] and automerge.get_row(tid)["stage"] == "ci_wait"
    fake.runs["abc"] = list(GREEN)
    automerge.advance(tid)
    assert fake.merged
    # timeout path
    fake.merged.clear()
    fake.runs["abc"] = [{"name": "t", "status": "queued", "conclusion": None}]
    tid2 = end(client, fake, pr="https://github.com/menkinds/fixer/pull/10", job="j2")
    monkeypatch.setattr(automerge, "_age", lambda since: 9999.0)
    automerge.advance(tid2)
    assert fake.wakes[-1]["event_type"] == "ci_failed" and fake.wakes[-1]["rules"] == ["ci_timeout"]


def test_deploy_failed_and_main_ci_red_wake(client, fake):
    fake.deploy_state = ("failed", "boom")
    tid = end(client, fake)
    automerge.advance(tid)
    assert [w["event_type"] for w in fake.wakes] == ["deploy_failed"]
    assert ("deploy", "fail", "tachikoma") in evs(tid)
    fake.wakes.clear()
    fake.deploy_state = ("done", "")
    fake.runs["mergesha"] = [{"name": "t", "status": "completed", "conclusion": "failure"}]
    tid2 = end(client, fake, pr="https://github.com/menkinds/fixer/pull/11", job="j3")
    automerge.advance(tid2)
    assert [w["event_type"] for w in fake.wakes] == ["main_ci_red"]


def test_conflict_creates_follow_up_without_waking_then_wakes_on_second(client, fake):
    fake.pr["mergeable_state"] = "dirty"
    tid = end(client, fake)
    assert fake.wakes == [] and fake.merged == []
    assert automerge.get_row(tid)["stage"] == "handed_off"
    follow = [t for t in db.list_tasks("personal") if t["id"] != tid]
    assert len(follow) == 1
    f = follow[0]
    assert f["repo"] == "menkinds/fixer" and f["triage"] == "now" and f["status"] == "new" and f["base"] == "claude/x"
    assert "origin/main" in f["prompt"] and "same branch" in f["prompt"] and "all tests" in f["prompt"]
    assert automerge.get_row(f["id"])["conflict_count"] == 1
    # the follow-up job ends and the PR still conflicts: Lucy wakes
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='done', pr_url=?, job_id='j9' WHERE id=?", (PR, f["id"]))
    automerge.on_job_end(db.get_task(f["id"]), "done", "ok", "ok")
    assert [(w["event_type"], w["task"]) for w in fake.wakes] == [("conflict", f["id"])]
    assert len(db.list_tasks("personal")) == 2  # no third task


def test_no_token_falls_back_to_waking_lucy(client, fake, monkeypatch):
    monkeypatch.setenv("FIXER_GITHUB_TOKEN", "")
    end(client, fake)
    assert fake.merged == [] and [w["event_type"] for w in fake.wakes] == ["needs_review"]


def test_job_ended_payload_has_event_type(env, monkeypatch, client):  # noqa: F811
    sent = []
    monkeypatch.setenv("FIXER_LUCY_WEBHOOK_URL", "http://x/w")
    monkeypatch.setenv("FIXER_LUCY_WEBHOOK_SECRET", "s3")
    monkeypatch.setattr(lucy_webhook, "_NoRedirect", lucy_webhook._NoRedirect)

    class R:
        status = 200
        def read(self, n): return b""
        def __enter__(self): return self
        def __exit__(self, *a): pass

    class O:
        def open(self, req, timeout=0):
            sent.append(json.loads(req.data))
            return R()

    monkeypatch.setattr(lucy_webhook.urllib.request, "build_opener", lambda *a: O())
    t, _ = task_with_pr(client)
    assert lucy_webhook.notify(t, "jj", "s", event_type="conflict", rules=["second_conflict"])
    assert sent[0]["event"] == "job_ended" and sent[0]["event_type"] == "conflict"
    assert sent[0]["rules_failed"] == ["second_conflict"]


# ---- per-repo dispatch lock ----

def test_repo_lock_blocks_same_repo_only(client, env, hook, monkeypatch, fake):  # noqa: F811
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    monkeypatch.setenv("FIXER_MAX_CONCURRENT", "3")
    a = make(client, repo="menkinds/fixer")
    b = make(client, repo="menkinds/fixer")
    c = make(client, repo="menkinds/parts")
    tachikoma.run_pass()
    states = {t: row(env, t) for t in (a, b, c)}
    sent_ids = [t for t, r in states.items() if r["status"] == "running"]
    assert len(sent_ids) == 2 and c in sent_ids  # other repos stay parallel
    waiting = states[b] if states[a]["status"] == "running" else states[a]
    assert waiting["dispatch_status"] == "waiting_repo" and "같은 저장소" in waiting["dispatch_note"]
    # job ended, PR open (pipeline waits): still blocked
    first = a if states[a]["status"] == "running" else b
    task, _ = db.get_task(first), None
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='done', pr_url=?, job_id='jz' WHERE id=?", (PR, first))
    automerge._open_row(db.get_task(first), "jz", "x")
    automerge._upd(first, stage="ci_wait")
    tachikoma.run_pass()
    other = b if first == a else a
    assert row(env, other)["status"] != "running"
    # PR merged: lock opens
    automerge._upd(first, stage="done", pr_state="merged")
    tachikoma.run_pass()
    assert row(env, other)["status"] == "running"


A, B, C, D = "menkinds/a", "menkinds/b", "menkinds/c", "menkinds/d"


@pytest.mark.parametrize("mine,theirs,blocked", [
    ((A, None), (A, None), True),
    ((A, None), (B, None), False),
    ((A, [B]), (B, None), True),
    ((B, None), (A, [B]), True),
    ((A, [B]), (C, [D]), False),
])
def test_repo_wait_uses_full_repo_set(env, mine, theirs, blocked):  # noqa: F811
    run = db.create_task("personal", "run", triage="now", repo=theirs[0], extra_repos=theirs[1])
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='running' WHERE id=?", (run["id"],))
    me = db.create_task("personal", "me", triage="now", repo=mine[0], extra_repos=mine[1])
    wait = automerge.repo_wait(db.get_task(me["id"]))
    assert bool(wait) is blocked
    if blocked:
        assert wait["task_id"] == run["id"] and "같은 저장소(menkinds/" in wait["reason"]


@pytest.mark.parametrize("mine,theirs,blocked", [
    ((A, None), (A, None), True),
    ((B, None), (A, [B]), True),
    ((A, [B]), (B, None), True),
    ((A, [B]), (C, [D]), False),
])
def test_repo_wait_checks_open_pr_stage_by_repo_set(env, mine, theirs, blocked):  # noqa: F811
    other = db.create_task("personal", "pr", triage="now", repo=theirs[0], extra_repos=theirs[1])
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='done', job_id='jz' WHERE id=?", (other["id"],))
    automerge._open_row(db.get_task(other["id"]), "jz", "x")
    automerge._upd(other["id"], stage="ci_wait")
    me = db.create_task("personal", "me", triage="now", repo=mine[0], extra_repos=mine[1])
    wait = automerge.repo_wait(db.get_task(me["id"]))
    assert bool(wait) is blocked
    if blocked:
        assert wait["stage"] == "ci_wait"


def test_review_pr_blocks_until_closed(client, env, fake):  # noqa: F811
    t, _ = task_with_pr(client)
    automerge._open_row(t, "j1", "x")  # stage review, pr open
    other = db.create_task("personal", "n", triage="now", repo="menkinds/fixer")
    assert automerge.repo_blocker(other)
    fake.pr["state"] = "closed"
    automerge.advance(t["id"])
    assert automerge.repo_blocker(other) is None


def test_diff_helpers():
    assert automerge.test_summary_ok("5 passed, 0 failed")
    assert not automerge.test_summary_ok("5 passed, 1 failed")
    assert not automerge.test_summary_ok("")
    assert automerge.risky_file("app/oauth.py") and automerge.risky_file("app/x.py") is None


def test_repo_page_lists_github_repos(client, fake):
    fake.repos = ["menkinds/hotdog", "menkinds/pantry"]
    automerge.refresh_github()  # the page reads only the database
    page = client.get("/repos").text
    assert "menkinds/hotdog" in page and "menkinds/pantry" in page and "menkinds/fixer" in page


def test_list_repos_skips_archived_caches_and_keeps_last_good(monkeypatch):
    calls = []

    def req(method, path, *a, **k):
        calls.append(path)
        if len(calls) > 1:
            raise github.GitHubError("GitHub HTTP 500", 500)
        return [{"full_name": "menkinds/a"}, {"full_name": "menkinds/old", "archived": True}]

    monkeypatch.setenv("FIXER_GITHUB_TOKEN", "fake-gh")
    monkeypatch.setattr(github, "_request", req)
    monkeypatch.setattr(github, "_repo_cache", (0.0, []))
    assert github.list_repos() == ["menkinds/a"]
    assert github.list_repos() == ["menkinds/a"] and len(calls) == 1  # cached
    monkeypatch.setattr(github, "_repo_cache", (-1e9, ["menkinds/a"]))  # expired
    assert github.list_repos() == ["menkinds/a"] and len(calls) == 2  # error keeps the last good list
    monkeypatch.setenv("FIXER_GITHUB_TOKEN", "")
    assert github.list_repos() == []


def test_check_runs_falls_back_to_actions_runs_on_403(monkeypatch):
    paths = []

    def req(method, path, *a, **k):
        paths.append(path)
        if "/check-runs" in path:
            raise github.GitHubError("GitHub HTTP 403", 403)
        return {"workflow_runs": [{"name": "test", "status": "completed", "conclusion": "success"}]}

    monkeypatch.setattr(github, "_request", req)
    assert github.check_runs("menkinds/x", "abc") == GREEN
    assert paths[1] == "/repos/menkinds/x/actions/runs?head_sha=abc&per_page=100&page=1"


def test_check_runs_other_errors_still_raise(monkeypatch):
    def req(method, path, *a, **k):
        raise github.GitHubError("GitHub HTTP 404", 404)

    monkeypatch.setattr(github, "_request", req)
    with pytest.raises(github.GitHubError):
        github.check_runs("menkinds/x", "abc")


def test_multi_repo_task_is_never_auto_merged(client, fake):
    task, summary = task_with_pr(client)
    db.update_task(task["id"], {"extra_repos": ["menkinds/nas-runner"]})
    automerge.on_job_end(db.get_task(task["id"]), "done", summary, summary)
    assert fake.merged == []
    assert [(w["event_type"], w["rules"]) for w in fake.wakes] == [("needs_review", ["multi_repo"])]



def test_ci_auto_follows_github_and_manual_overrides(client, fake):
    fake.ci = {"menkinds/pantry": False, "menkinds/meeting": True}
    assert automerge.get_policy("menkinds/pantry")["has_ci"] is False          # found: no PR runs
    assert automerge.get_policy("menkinds/meeting")["has_ci"] is True          # found: PR runs
    assert automerge.get_policy("menkinds/unknown")["has_ci"] is True          # GitHub could not tell: old default
    assert automerge.get_policy("menkinds/studios")["has_ci"] is False         # old default for studios
    automerge.set_policy("menkinds/pantry", True, "", "on")
    p = automerge.get_policy("menkinds/pantry")
    assert p["has_ci"] is True and p["ci_mode"] == "on"
    automerge.set_policy("menkinds/pantry", True, "", "auto")
    assert automerge.get_policy("menkinds/pantry")["has_ci"] is False
    r = client.post("/repos", data={"repo": "menkinds/meeting", "auto_merge": "1", "ci_mode": "auto"}, follow_redirects=False)
    assert r.status_code == 303 and automerge.get_policy("menkinds/meeting")["ci_mode"] == "auto"
    assert client.post("/repos", data={"repo": "menkinds/meeting", "ci_mode": "maybe"}).status_code == 400
    automerge.refresh_github()
    page = client.get("/repos").text
    assert 'name="ci_mode"' in page and "감지: 있음" in page


def test_old_saved_rows_become_auto(client, fake):
    from app import db
    automerge.get_policy("menkinds/x")  # makes sure the column exists
    with db.immediate() as conn:
        conn.execute("INSERT INTO repo_policy (repo, auto_merge, deploy_task, has_ci, updated_at) VALUES"
                     " ('menkinds/old', 1, NULL, 0, '2026-12-01')")
    fake.ci = {"menkinds/old": True}
    p = automerge.get_policy("menkinds/old")
    assert p["ci_mode"] == "auto" and p["has_ci"] is True


def test_has_pr_ci_reads_pull_request_runs_and_caches(monkeypatch):
    calls = []
    monkeypatch.setenv("FIXER_GITHUB_TOKEN", "fake")
    github._ci_cache.clear()

    def req(method, path, body=None, accept=None):
        calls.append(path)
        if "boom" in path:
            raise github.GitHubError("x", 500)
        return {"total_count": 3 if "yes" in path else 0}
    monkeypatch.setattr(github, "_request", req)
    assert github.has_pr_ci("menkinds/yes") is True and github.has_pr_ci("menkinds/no") is False
    assert github.has_pr_ci("menkinds/yes") is True and len(calls) == 2  # cached
    assert calls[0] == "/repos/menkinds/yes/actions/runs?event=pull_request&per_page=1"
    assert github.has_pr_ci("menkinds/boom") is None
    monkeypatch.delenv("FIXER_GITHUB_TOKEN")
    assert github.has_pr_ci("menkinds/zzz") is None

def test_lane_inbox_shows_waiting_badge(client, env, hook, monkeypatch, fake):  # noqa: F811
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    monkeypatch.setenv("FIXER_MAX_CONCURRENT", "3")
    a = make(client, repo="menkinds/fixer")
    b = make(client, repo="menkinds/fixer")
    tachikoma.run_pass()
    waiting = b if row(env, a)["status"] == "running" else a
    assert row(env, waiting)["dispatch_status"] == "waiting_repo"
    html = client.get("/personal").text
    assert html.count("data-waiting-repo") == 1 and "대기중" in html and "clock" in html
    assert "같은 저장소" in html


def held_by_env_file(client, fake):  # noqa: F811
    fake.diff = "diff --git a/synology/.env.example b/synology/.env.example\n+FIXER_X=\n"
    tid = end(client, fake)
    assert fake.merged == [] and automerge.get_row(tid)["stage"] == "review"
    return tid


def test_owner_approves_held_pr_then_deploy_follows(client, fake):  # noqa: F811
    tid = held_by_env_file(client, fake)
    assert automerge.can_approve(db.get_task(tid), automerge.get_row(tid))
    ok, msg = automerge.approve_merge(tid)
    assert ok and fake.merged == [("menkinds/fixer", 9, "abc")]
    assert fake.deploys == ["bot-update-fixer"] and automerge.advance(tid) == "done"
    assert not automerge.can_approve(db.get_task(tid), automerge.get_row(tid))  # the button goes away


@pytest.mark.parametrize("setup,word", [
    (lambda f: f.pr.update(mergeable_state="dirty"), "충돌"),
    (lambda f: f.runs.update(abc=[{"name": "test", "status": "completed", "conclusion": "failure"}]), "실패"),
    (lambda f: f.runs.update(abc=[{"name": "test", "status": "in_progress", "conclusion": None}]), "돌고"),
    (lambda f: f.pr.update(state="closed"), "닫혔"),
])
def test_approve_still_refuses_unsafe_pr(client, fake, setup, word):  # noqa: F811
    tid = held_by_env_file(client, fake)
    fake.ci["menkinds/fixer"] = True
    setup(fake)
    ok, msg = automerge.approve_merge(tid)
    assert not ok and word in msg and fake.merged == []


def test_draft_pr_is_held_then_marked_ready_on_approval(client, fake, monkeypatch):  # noqa: F811
    fake.pr.update(draft=True, node_id="PR_x")
    tid = end(client, fake)
    row = automerge.get_row(tid)
    assert fake.merged == [] and row["stage"] == "review" and "draft_pr" in (row["note"] or "")
    readied = []
    def ready(node):
        readied.append(node)
        fake.pr["draft"] = False
    monkeypatch.setattr(github, "mark_ready", ready)
    ok, msg = automerge.approve_merge(tid)
    assert ok and readied == ["PR_x"] and fake.merged == [("menkinds/fixer", 9, "abc")]


def test_draft_that_cannot_be_readied_is_not_merged(client, fake, monkeypatch):  # noqa: F811
    tid = held_by_env_file(client, fake)
    fake.pr.update(draft=True, node_id="PR_x")
    def boom(node):
        raise github.GitHubError("GitHub HTTP 403", 403)
    monkeypatch.setattr(github, "mark_ready", boom)
    ok, msg = automerge.approve_merge(tid)
    assert not ok and "초안" in msg and fake.merged == []


def test_mark_ready_uses_graphql(monkeypatch):
    calls = []
    monkeypatch.setattr(github, "_request", lambda m, path, body=None, **k: calls.append((m, path, body)) or {"data": {}})
    github.mark_ready("PR_x")
    assert calls[0][:2] == ("POST", "/graphql") and calls[0][2]["variables"] == {"id": "PR_x"}
    monkeypatch.setattr(github, "_request", lambda *a, **k: {"errors": [{"message": "nope"}]})
    with pytest.raises(github.GitHubError):
        github.mark_ready("PR_x")


def test_approve_button_and_route(client, fake):  # noqa: F811
    tid = held_by_env_file(client, fake)
    page = client.get(f"/personal/tasks/{tid}").text
    assert f"/personal/tasks/{tid}/approve-merge" in page and "확인하고 병합" in page
    r = client.post(f"/personal/tasks/{tid}/approve-merge", follow_redirects=False)
    assert r.status_code == 303 and fake.merged
    assert "확인하고 병합" not in client.get(f"/personal/tasks/{tid}").text


def test_no_button_for_multi_repo_task(client, fake):  # noqa: F811
    tid = held_by_env_file(client, fake)
    db.update_task(tid, {"extra_repos": "menkinds/parts"})
    ok, _ = automerge.approve_merge(tid)
    assert not ok and fake.merged == []


# ---- review questions (Hermes -> Lucy -> owner) and multi-repo approve ----

def review_qs(tid):
    return [q for q in db.list_questions(None) if q["task_id"] == tid and q["agent"] == automerge.REVIEW_AGENT]


def test_held_pr_makes_no_question_and_agent_pr_question_closes_on_merge(client, fake, monkeypatch):  # noqa: F811
    tid = held_by_env_file(client, fake)
    assert review_qs(tid) == []  # the job-end webhook is the only signal for a PR
    q = db.create_lucy_question("personal", "lara", "병합해도 되나요?", None, tid, "menkinds/fixer", PR)
    ok, _ = automerge.approve_merge(tid)
    assert ok and db.get_question(q["id"])["status"] == "answered"  # closed by itself once merged
    assert "PR merged" in db.get_question(q["id"])["answer"]


def test_pr_question_closes_when_pr_is_merged_on_github(client, fake):  # noqa: F811
    tid = end(client, fake, repo="menkinds/other")  # auto merge off
    q = db.create_lucy_question("personal", "lara", "병합해도 되나요?", None, tid, "menkinds/other", PR)
    fake.pr.update(merged=True, state="closed")
    automerge.advance(tid)
    assert db.get_question(q["id"])["status"] == "answered"


def multi_task(client, fake, extra_state=None):  # noqa: F811
    task, _ = task_with_pr(client)
    tid = task["id"]
    db.update_task(tid, {"extra_repos": "menkinds/nas-runner"})
    db.set_extra_prs(tid, "j1", [{"repo": "menkinds/nas-runner", "pr_url": "https://github.com/menkinds/nas-runner/pull/111"}])
    prs = {"menkinds/fixer": dict(fake.pr), "menkinds/nas-runner": {**fake.pr, "head_sha": "nr", **(extra_state or {})}}
    fake.runs["nr"] = list(GREEN)
    import app.github as gh
    gh_get = lambda r, n: dict(prs[r])  # noqa: E731
    automerge.github.get_pr = gh_get
    automerge.on_job_end(db.get_task(tid), "done", "ok", "ok")
    assert automerge.get_row(tid)["stage"] == "review" and fake.merged == []
    return tid, gh


def test_multi_repo_approve_merges_other_repo_first(client, fake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(github, "get_pr", github.get_pr)  # restored after the test
    tid, _ = multi_task(client, fake)
    assert automerge.can_approve(db.get_task(tid), automerge.get_row(tid))
    ok, msg = automerge.approve_merge(tid)
    assert ok and "2곳" in msg
    assert fake.merged == [("menkinds/nas-runner", 111, "nr"), ("menkinds/fixer", 9, "abc")]


def test_multi_repo_approve_merges_nothing_when_one_pr_is_bad(client, fake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(github, "get_pr", github.get_pr)
    tid, _ = multi_task(client, fake, {"mergeable_state": "dirty"})
    ok, msg = automerge.approve_merge(tid)
    assert not ok and "menkinds/nas-runner#111" in msg and "충돌" in msg and fake.merged == []


def test_waiting_task_page_shows_blocker_deadline_and_recheck(client, env, hook, monkeypatch, fake):  # noqa: F811
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    monkeypatch.setenv("FIXER_MAX_CONCURRENT", "3")
    a = make(client, repo="menkinds/fixer")
    b = make(client, repo="menkinds/fixer")
    tachikoma.run_pass()
    first, waiting = (a, b) if row(env, a)["status"] == "running" else (b, a)
    wait = automerge.repo_wait(db.get_task(waiting))
    assert wait["task_id"] == first and wait["stage"] == "running" and wait["until"]
    html = client.get(f"/personal/tasks/{waiting}").text
    assert f"/personal/tasks/{first}" in html and "늦어도" in html and "분 남음" in html
    assert f'action="/personal/tasks/{waiting}/recheck"' in html

    # job ended, PR merged, deploy waits: the deadline is 2 x the CI limit after the stage began
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='done', pr_url=?, job_id='jz' WHERE id=?", (PR, first))
    automerge._open_row(db.get_task(first), "jz", "x")
    automerge._upd(first, stage="deploy_wait", stage_since="2026-01-01T00:00:00+00:00")
    wait = automerge.repo_wait(db.get_task(waiting))
    assert wait["stage"] == "deploy_wait" and wait["until"] == "2026-01-01T00:40:00+00:00"
    assert "시간이 지났습니다" in client.get(f"/personal/tasks/{waiting}").text

    # recheck: the blocker leaves its stage, the waiting task is sent at once
    automerge._upd(first, stage="done", pr_state="merged")
    r = client.post(f"/personal/tasks/{waiting}/recheck", follow_redirects=False)
    assert r.status_code == 303 and row(env, waiting)["status"] == "running"


def test_review_blocker_has_no_deadline(client, env, fake):  # noqa: F811
    t, _ = task_with_pr(client)
    automerge._open_row(t, "j1", "x")  # stage review, pr open
    other = db.create_task("personal", "n", triage="now", repo="menkinds/fixer")
    wait = automerge.repo_wait(other)
    assert wait["stage"] == "review" and wait["until"] is None


def test_conflict_follow_up_prompt_starts_with_task_heading(client, fake):
    fake.pr["mergeable_state"] = "dirty"
    tid = end(client, fake)
    f = [t for t in db.list_tasks("personal") if t["id"] != tid][0]
    assert f["prompt"].startswith(f"# Task: [충돌 해결] {db.get_task(tid)['title']} (menkinds/fixer)\n\n")


@pytest.mark.parametrize("state,merged,how", [("closed", True, "병합됨"), ("closed", False, "닫힘")])
def test_stale_conflict_follow_up_is_closed_not_sent(client, env, hook, monkeypatch, fake, state, merged, how):  # noqa: F811
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    fake.pr["mergeable_state"] = "dirty"
    tid = end(client, fake)
    f = [t for t in db.list_tasks("personal") if t["id"] != tid][0]
    fake.pr.update(state=state, merged=merged)  # the owner merged or closed the PR while the follow-up waited
    tachikoma.run_pass()
    assert row(env, f["id"])["status"] == "closed" and row(env, f["id"])["job_id"] is None
    assert automerge.get_row(f["id"])["stage"] == "done" and how in automerge.get_row(f["id"])["note"]


def test_open_conflict_follow_up_is_still_sent(client, env, hook, monkeypatch, fake):  # noqa: F811
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    fake.pr["mergeable_state"] = "dirty"
    tid = end(client, fake)
    f = [t for t in db.list_tasks("personal") if t["id"] != tid][0]
    tachikoma.run_pass()
    assert row(env, f["id"])["status"] == "running"


def _open_pr_task(env, pr_url):  # noqa: F811
    other = db.create_task("personal", "blocker", triage="now", repo=A)
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='done', job_id='jz', pr_url=? WHERE id=?", (pr_url, other["id"]))
    automerge._open_row(db.get_task(other["id"]), "jz", "x")
    automerge._upd(other["id"], stage="ci_wait")
    return other


@pytest.mark.parametrize("fix_pr,waits", [
    (None, True),                                   # normal task: still waits
    ("139", False), ("#139", False),                # number of the blocking PR
    ("https://github.com/menkinds/a/pull/139", False),
    ("140", True),                                  # other PR: still waits
    ("https://github.com/menkinds/b/pull/139", True),
])
def test_fix_pr_skips_only_the_blocking_pr(env, fix_pr, waits):  # noqa: F811
    _open_pr_task(env, "https://github.com/menkinds/a/pull/139")
    me = db.create_task("personal", "fix", triage="now", repo=A, fix_pr=fix_pr)
    task = db.get_task(me["id"])
    assert bool(automerge.repo_wait(task)) is waits
    assert bool(automerge.fix_skip(task)) is (not waits and fix_pr is not None)


def test_fix_pr_task_is_dispatched_but_one_job_per_repo(env):  # noqa: F811
    _open_pr_task(env, "https://github.com/menkinds/a/pull/139")
    me = db.create_task("personal", "fix", triage="now", repo=A, fix_pr=139)
    assert automerge.repo_blocker(db.get_task(me["id"])) is None
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='running' WHERE id=?", (me["id"],))
    twin = db.create_task("personal", "fix2", triage="now", repo=A, fix_pr=139)
    wait = automerge.repo_wait(db.get_task(twin["id"]))
    assert wait and wait["stage"] == "running"  # only one fix job at a time


def test_fix_pr_validation_and_update(env):  # noqa: F811
    with pytest.raises(db.TaskError):
        db.create_task("personal", "x", repo=A, fix_pr="abc")
    t = db.create_task("personal", "x", repo=A)
    assert db.update_task(t["id"], {"fix_pr": "#7"})["fix_pr"] == "7"
    assert db.update_task(t["id"], {"fix_pr": ""})["fix_pr"] is None


def test_resent_task_that_waits_for_the_repo_goes_out_when_the_lock_opens(client, env, hook, monkeypatch, fake):  # noqa: F811
    """A task with an old job (sent before, now back after a failed send) that hits the repo lock must not stay
    'waiting_repo' forever: once the blocking PR lands it is sent like any other task."""
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    monkeypatch.setenv("FIXER_MAX_CONCURRENT", "3")
    blocker, _ = task_with_pr(client)
    automerge._open_row(blocker, "j1", "x")  # stage review, PR open: holds menkinds/fixer
    again = make(client, repo="menkinds/fixer")
    with db.immediate() as conn:  # it ran once before and its send failed: it may come back
        conn.execute("UPDATE tasks SET job_id='old-job', dispatch_status='failed' WHERE id=?", (again,))
    tachikoma.run_pass()
    assert row(env, again)["dispatch_status"] == "waiting_repo"
    fake.pr["state"] = "closed"  # the blocking PR is closed (or merged)
    automerge.advance(blocker["id"])
    tachikoma.run_pass()
    assert row(env, again)["status"] == "running"


def _review_blocking(client, env, fake, hours, ci="red"):  # noqa: F811
    """A review PR (CI red) that has held the repo for `hours`, and one task waiting behind it."""
    blocker, _ = task_with_pr(client)
    automerge._open_row(blocker, "j1", "x")
    automerge._upd(blocker["id"], stage="review", ci_result=ci, stage_since=db.ts_after(-hours * 3600))
    waiter = db.create_task("personal", "뒤 작업", triage="now", repo="menkinds/fixer")
    db.set_dispatch(waiter["id"], "waiting_repo", automerge.repo_blocker(waiter))
    fake.runs[fake.pr["head_sha"]] = [{"name": "pytest", "status": "completed", "conclusion": "failure"}]
    return blocker, waiter


def _fix_tasks():
    conn = db.connect()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM tasks WHERE fix_pr IS NOT NULL")]
    finally:
        conn.close()


def test_red_review_pr_that_blocks_gets_one_fix_task(client, env, fake):  # noqa: F811
    blocker, waiter = _review_blocking(client, env, fake, hours=3)
    automerge.advance(blocker["id"])
    automerge.advance(blocker["id"])  # a second tick makes no second task
    fixes = _fix_tasks()
    assert len(fixes) == 1 and fixes[0]["fix_pr"] == PR and fixes[0]["title"].startswith("[CI 수정]")
    assert "pytest" in fixes[0]["prompt"] and "Do not skip" in fixes[0]["prompt"]
    assert automerge.repo_blocker(db.get_task(fixes[0]["id"])) is None  # it fixes that PR: it does not wait for it
    assert automerge.get_row(fixes[0]["id"])["note"] == "ci_fix"


def test_fix_task_starts_soon_and_carries_the_failing_log(client, env, fake, monkeypatch):  # noqa: F811
    """A red PR that blocks others gets its fix task within 30 minutes, with the CI log FIXER can read."""
    monkeypatch.setattr(github, "failed_log", lambda repo, sha: "FAILED tests/test_site.py::test_x - outside viewport")
    blocker, _ = _review_blocking(client, env, fake, hours=0.5)
    automerge.advance(blocker["id"])
    fixes = _fix_tasks()
    assert len(fixes) == 1 and "outside viewport" in fixes[0]["prompt"]


def test_after_max_fix_tasks_lucy_is_told_once(client, env, fake):  # noqa: F811
    blocker, _ = _review_blocking(client, env, fake, hours=3)
    for i in range(automerge.MAX_CI_FIX_TASKS):
        automerge.advance(blocker["id"])
        with db.immediate() as conn:  # the fix ran, pushed a new head, CI is red again
            conn.execute("UPDATE tasks SET status='done' WHERE fix_pr IS NOT NULL")
        fake.pr["head_sha"] = f"{i:040d}"
        fake.runs[fake.pr["head_sha"]] = [{"name": "pytest", "status": "completed", "conclusion": "failure"}]
    automerge.advance(blocker["id"])
    automerge.advance(blocker["id"])
    assert len(_fix_tasks()) == automerge.MAX_CI_FIX_TASKS
    stuck = [w for w in fake.wakes if w.get("event_type") == "ci_stuck"]
    # notify() itself sends one job id once (claim_webhook); the fake records every call
    assert stuck and {(w["task"], w["job"]) for w in stuck} == {(blocker["id"], "j1+ci-stuck")}


def test_no_fix_task_when_young_green_or_blocking_nobody(client, env, fake):  # noqa: F811
    blocker, waiter = _review_blocking(client, env, fake, hours=0.1)  # too young
    automerge.advance(blocker["id"])
    assert _fix_tasks() == []
    automerge._upd(blocker["id"], stage_since=db.ts_after(-3 * 3600))
    fake.runs[fake.pr["head_sha"]] = [{"name": "pytest", "status": "completed", "conclusion": "success"}]
    automerge.advance(blocker["id"])  # CI is green now: nothing to fix
    assert _fix_tasks() == []
    db.set_dispatch(waiter["id"], "sent", "x")  # nobody waits any more
    fake.runs[fake.pr["head_sha"]] = [{"name": "pytest", "status": "completed", "conclusion": "failure"}]
    automerge.advance(blocker["id"])
    assert _fix_tasks() == []


def test_long_block_sends_one_alert_a_day(client, env, fake, monkeypatch):  # noqa: F811
    from app import telegram
    sent = []
    monkeypatch.setattr(telegram, "send", lambda text, alert_key=None, **kw: sent.append((text, alert_key)) or "sent")
    blocker, _ = _review_blocking(client, env, fake, hours=30, ci="green")
    automerge.advance(blocker["id"])
    assert len(sent) == 1 and sent[0][1] == f"review-stall:{blocker['id']}"
    assert "30시간" in sent[0][0] and "1개" in sent[0][0] and PR in sent[0][0]
    assert _fix_tasks() == []  # CI was not the reason: no fix task


def test_unreadable_pr_state_is_shown_and_recorded_once(client, env, fake, monkeypatch):  # noqa: F811
    blocker, waiter = _review_blocking(client, env, fake, hours=0, ci="green")

    def boom(r, n):
        raise github.GitHubError("down")
    monkeypatch.setattr(github, "get_pr", boom)
    automerge.advance(blocker["id"])
    automerge.advance(blocker["id"])
    assert automerge.get_row(blocker["id"])["note"].startswith(automerge.CHECK_FAIL)
    assert len([e for e in evs(blocker["id"]) if e[0] == "pr_check"]) == 1
    w = automerge.repo_wait(db.get_task(waiter["id"]))
    assert automerge.CHECK_FAIL in w["reason"] and w["check_error"]
    monkeypatch.setattr(github, "get_pr", lambda r, n: dict(fake.pr))  # GitHub answers again
    automerge.advance(blocker["id"])
    assert not automerge.get_row(blocker["id"])["note"]
    assert automerge.CHECK_FAIL not in automerge.repo_wait(db.get_task(waiter["id"]))["reason"]


def test_old_repo_wait_note_is_not_shown_as_the_reason_when_nothing_blocks(client, env, monkeypatch, fake):  # noqa: F811
    """The wait note is written once; when the blocker is gone the page says why the task is still here instead."""
    monkeypatch.setenv("FIXER_MAX_CONCURRENT", "1")
    t = db.create_task("personal", "뒤 작업", triage="now", repo="menkinds/fixer")
    db.set_dispatch(t["id"], "waiting_repo", "같은 저장소(menkinds/fixer)의 PR이 아직 열려 있어 기다립니다: 옛 작업")
    busy = db.create_task("personal", "다른 저장소 작업", triage="now", repo="menkinds/other")
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='running' WHERE id=?", (busy["id"],))
    html = client.get(f"/personal/tasks/{t['id']}").text
    assert "이제 막지 않습니다" in html and "1개가 실행 중" in html and "이전 기록" in html
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='done' WHERE id=?", (busy["id"],))
    assert "곧 보냅니다" in client.get(f"/personal/tasks/{t['id']}").text
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET retry_count=3 WHERE id=?", (t["id"],))
    assert "3번 실패" in client.get(f"/personal/tasks/{t['id']}").text


# ---- parent PR goes back to review after its fix PR landed ----------------------------

FIX_PR = "https://github.com/menkinds/fixer/pull/10"


def parent_and_fix(client, fake, fix_pr_url=FIX_PR, fix_ref="9"):  # noqa: F811
    parent, _ = task_with_pr(client)
    automerge._open_row(parent, "j1", "x")
    fix = db.create_task("personal", "fix", triage="now", repo="menkinds/fixer", fix_pr=fix_ref)
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='done', pr_url=?, job_id='jf' WHERE id=?", (fix_pr_url, fix["id"]))
    prs = {9: fake.pr, 10: {"state": "closed", "merged": True, "mergeable_state": "clean", "head_sha": "f", "head_ref": "b"}}
    return parent, fix, prs


def fix_wakes(fake, parent):
    return [w for w in fake.wakes if w["task"] == parent["id"] and "+fix:" in w["job"]]


def test_fix_pr_merged_sends_parent_review_event_once(client, fake, monkeypatch):  # noqa: F811
    parent, fix, prs = parent_and_fix(client, fake)
    monkeypatch.setattr(github, "get_pr", lambda r, n: dict(prs[n]))
    automerge.advance(parent["id"])
    w = fix_wakes(fake, parent)
    assert len(w) == 1 and w[0]["event_type"] == "needs_review" and w[0]["job"] == f"j1+fix:{fix['id']}"
    assert fake.merged == []  # FIXER never merges here
    ev_id = lucy_webhook.job_event_id(parent["id"], w[0]["job"], "needs_review")
    db.register_lucy_event(ev_id, "job_ended", parent["id"], w[0]["job"], "{}")
    automerge.advance(parent["id"])
    assert len(fix_wakes(fake, parent)) == 1


def test_direct_push_fix_also_sends_event(client, fake):  # noqa: F811
    parent, fix, _ = parent_and_fix(client, fake, fix_pr_url=None)
    automerge.advance(parent["id"])
    assert len(fix_wakes(fake, parent)) == 1


def test_parent_ci_pending_waits_then_sends(client, fake, monkeypatch):  # noqa: F811
    parent, fix, prs = parent_and_fix(client, fake)
    monkeypatch.setattr(github, "get_pr", lambda r, n: dict(prs[n]))
    fake.runs["abc"] = [{"name": "test", "status": "in_progress", "conclusion": None}]
    automerge.advance(parent["id"])
    assert fix_wakes(fake, parent) == []
    assert "CI 확인 중" in automerge._pr_state_note(automerge.get_row(parent["id"]))
    fake.runs["abc"] = list(GREEN)
    automerge.advance(parent["id"])
    assert len(fix_wakes(fake, parent)) == 1
    assert "CI 통과, 머지 대기" in automerge._pr_state_note(automerge.get_row(parent["id"]))


def test_waiting_repo_reason_shows_parent_pr_state(client, fake, monkeypatch):  # noqa: F811
    parent, fix, prs = parent_and_fix(client, fake)
    monkeypatch.setattr(github, "get_pr", lambda r, n: dict(prs[n]))
    automerge.advance(parent["id"])
    other = db.create_task("personal", "n", triage="now", repo="menkinds/fixer")
    assert "PR #9: CI 통과, 머지 대기" in automerge.repo_blocker(other)


@pytest.mark.parametrize("state", [{"state": "closed", "merged": True}, {"state": "closed", "merged": False}])
def test_parent_pr_closed_or_merged_sends_no_event(client, fake, monkeypatch, state):  # noqa: F811
    parent, fix, prs = parent_and_fix(client, fake)
    fake.pr.update(state)
    monkeypatch.setattr(github, "get_pr", lambda r, n: dict(prs[n]))
    automerge.advance(parent["id"])
    assert fix_wakes(fake, parent) == []


def test_fix_pr_not_merged_yet_sends_no_event(client, fake, monkeypatch):  # noqa: F811
    parent, fix, prs = parent_and_fix(client, fake)
    prs[10] = {**prs[10], "state": "open", "merged": False}
    monkeypatch.setattr(github, "get_pr", lambda r, n: dict(prs[n]))
    automerge.advance(parent["id"])
    assert fix_wakes(fake, parent) == []


def test_no_fix_pr_means_no_change(client, fake):  # noqa: F811
    parent, _ = task_with_pr(client)
    automerge._open_row(parent, "j1", "x")
    other = db.create_task("personal", "plain", triage="now", repo="menkinds/fixer")
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='done', pr_url=?, job_id='jx' WHERE id=?", (FIX_PR, other["id"]))
    automerge.advance(parent["id"])
    assert fake.wakes == []


# ---- a review PR that is stuck: conflict shown, Lucy told, replaced PR closed ---------------


def test_dirty_review_pr_is_shown_as_conflict_not_green(client, env, fake):  # noqa: F811
    blocker, waiter = _review_blocking(client, env, fake, hours=0, ci="green")
    fake.pr["mergeable_state"] = "dirty"
    automerge.advance(blocker["id"])
    reason = automerge.repo_blocker(db.get_task(waiter["id"]))
    assert "PR #9: 충돌, 해결 필요" in reason and "머지 대기" not in reason
    fake.pr["mergeable_state"] = "clean"  # resolved on the branch
    automerge.advance(blocker["id"])
    assert "충돌" not in automerge.repo_blocker(db.get_task(waiter["id"]))


def test_dirty_review_pr_that_blocks_wakes_lucy_once(client, env, fake):  # noqa: F811
    blocker, waiter = _review_blocking(client, env, fake, hours=3, ci="green")
    fake.pr["mergeable_state"] = "dirty"
    automerge.advance(blocker["id"])
    w = [x for x in fake.wakes if x["job"] == "j1+conflict"]
    assert len(w) == 1 and w[0]["event_type"] == "conflict"
    db.register_lucy_event(lucy_webhook.job_event_id(blocker["id"], "j1+conflict", "conflict"), "job_ended",
                           blocker["id"], "j1+conflict", "{}")
    automerge.advance(blocker["id"])
    assert len([x for x in fake.wakes if x["job"] == "j1+conflict"]) == 1


def test_dirty_review_pr_young_or_blocking_nobody_does_not_wake(client, env, fake):  # noqa: F811
    blocker, waiter = _review_blocking(client, env, fake, hours=1, ci="green")
    fake.pr["mergeable_state"] = "dirty"
    automerge.advance(blocker["id"])
    db.set_dispatch(waiter["id"], "sent", "x")
    automerge._upd(blocker["id"], stage_since=db.ts_after(-3 * 3600))
    automerge.advance(blocker["id"])
    assert fake.wakes == []


def test_parent_replaced_by_merged_pr_on_main_is_closed(client, fake, monkeypatch):  # noqa: F811
    parent, fix, prs = parent_and_fix(client, fake)
    prs[9]["mergeable_state"] = "dirty"
    prs[10]["base_ref"] = "main"
    closed = []

    def close(r, n, comment):
        closed.append((r, n, comment))
        prs[n]["state"] = "closed"
    monkeypatch.setattr(github, "get_pr", lambda r, n: dict(prs[n]))
    monkeypatch.setattr(github, "close_pr", close)
    automerge.advance(parent["id"])
    assert closed and closed[0][:2] == ("menkinds/fixer", 9) and FIX_PR in closed[0][2]
    assert automerge.get_row(parent["id"])["pr_state"] == "closed"
    assert fix_wakes(fake, parent) == []  # nothing left to review
    other = db.create_task("personal", "n", triage="now", repo="menkinds/fixer")
    assert automerge.repo_blocker(other) is None


def test_fix_pr_merged_into_parent_branch_does_not_close_parent(client, fake, monkeypatch):  # noqa: F811
    parent, fix, prs = parent_and_fix(client, fake)
    prs[10]["base_ref"] = fake.pr["head_ref"]
    monkeypatch.setattr(github, "get_pr", lambda r, n: dict(prs[n]))
    monkeypatch.setattr(github, "close_pr", lambda *a: pytest.fail("must not close"))
    automerge.advance(parent["id"])
    assert len(fix_wakes(fake, parent)) == 1


def test_no_new_fix_task_while_the_pr_head_has_not_changed(client, env, fake):  # noqa: F811
    """A done fix task whose change never reached the PR (same head commit, CI still red) must not
    make FIXER send one more fix task every tick: one per head commit."""
    blocker, _ = _review_blocking(client, env, fake, hours=3)
    automerge.advance(blocker["id"])
    first = _fix_tasks()
    assert len(first) == 1
    with db.immediate() as conn:  # the fix job ended (it opened its own PR that is not merged)
        conn.execute("UPDATE tasks SET status='done' WHERE id=?", (first[0]["id"],))
    automerge.advance(blocker["id"])
    automerge.advance(blocker["id"])
    assert len(_fix_tasks()) == 1
    old = fake.pr["head_sha"]  # a new commit lands on the PR branch and its CI is red again
    fake.pr["head_sha"] = "f" * 40
    fake.runs[fake.pr["head_sha"]] = fake.runs[old]
    automerge.advance(blocker["id"])
    assert len(_fix_tasks()) == 2


def test_failed_log_keeps_only_failing_lines_of_red_jobs(monkeypatch):
    def req(method, path, body=None, accept=None):
        if "/actions/runs?" in path:
            return {"workflow_runs": [{"id": 1, "conclusion": "failure"}, {"id": 2, "conclusion": "success"}]}
        assert path.endswith("/actions/runs/1/jobs")
        return {"jobs": [{"id": 7, "name": "test", "conclusion": "failure"}, {"id": 8, "conclusion": "success"}]}
    log = ("2026-12-17T11:55:43.6Z collected 383 items\n"
           "2026-12-17T11:55:43.6Z E   AssertionError: command-palette is outside the viewport\n"
           "2026-12-17T11:55:43.6Z (node) DeprecationWarning: url.parse() prone to errors\n"
           "2026-12-17T11:55:43.6Z FAILED tests/test_site.py::test_x\n")
    seen = []
    monkeypatch.setattr(github, "_request", req)
    monkeypatch.setattr(github, "_job_log", lambda repo, jid: seen.append(jid) or log)
    out = github.failed_log("menkinds/parts", "abc")
    assert seen == [7] and "outside the viewport" in out and "FAILED tests/test_site.py::test_x" in out
    assert "collected" not in out and "DeprecationWarning" not in out and "2026-12-17T" not in out


def test_failed_log_is_empty_when_github_fails(monkeypatch):
    def boom(*a, **kw):
        raise github.GitHubError("GitHub HTTP 403", 403)
    monkeypatch.setattr(github, "_request", boom)
    assert github.failed_log("menkinds/parts", "abc") == ""
# ---- "지금 다시 확인" gives a visible result ------------------------------------------------


def _mainci_blocker(env, monkeypatch, fake):  # noqa: F811
    """A blocker in mainci_wait (merged, main CI judged on GitHub) and a task of the same repo waiting behind it."""
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    monkeypatch.setenv("FIXER_MAX_CONCURRENT", "3")
    blocker = db.create_task("personal", "앞 작업", triage="now", repo="menkinds/fixer")
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='done', pr_url=?, job_id='jb' WHERE id=?", (PR, blocker["id"]))
    automerge._open_row(db.get_task(blocker["id"]), "jb", "x")
    automerge._upd(blocker["id"], stage="mainci_wait", pr_state="merged", merge_sha="mergesha")
    waiter = db.create_task("personal", "뒤 작업", triage="now", repo="menkinds/fixer")
    tachikoma.run_pass()
    assert db.get_task(waiter["id"])["dispatch_status"] == "waiting_repo"
    return blocker["id"], waiter["id"]


def test_recheck_green_main_ci_releases_and_sends(client, env, monkeypatch, fake):  # noqa: F811
    blocker, waiter = _mainci_blocker(env, monkeypatch, fake)
    r = client.post(f"/personal/tasks/{waiter}/recheck", follow_redirects=False)
    assert r.status_code == 303 and "msg=recheck_sent" in r.headers["location"]
    assert automerge.get_row(blocker)["stage"] == "done"
    assert db.get_task(waiter)["dispatch_status"] != "waiting_repo"
    assert "지금 보냈습니다" in client.get(r.headers["location"]).text


def test_recheck_running_main_ci_says_still_waiting(client, env, monkeypatch, fake):  # noqa: F811
    blocker, waiter = _mainci_blocker(env, monkeypatch, fake)
    fake.runs["mergesha"] = [{"name": "t", "status": "in_progress", "conclusion": None}]
    r = client.post(f"/personal/tasks/{waiter}/recheck", follow_redirects=False)
    assert "msg=recheck_wait" in r.headers["location"]
    assert automerge.get_row(blocker)["stage"] == "mainci_wait"
    assert db.get_task(waiter)["dispatch_status"] == "waiting_repo"
    page = client.get(r.headers["location"]).text
    assert "아직 기다립니다" in page and "앞 작업" in page and "병합 뒤 main CI 기다리는 중" in page and "늦어도" in page


def test_recheck_exception_shows_failure_not_500(client, env, monkeypatch, fake):  # noqa: F811
    blocker, waiter = _mainci_blocker(env, monkeypatch, fake)

    def boom(task):
        raise RuntimeError("x")

    monkeypatch.setattr(automerge, "recheck", boom)
    r = client.post(f"/personal/tasks/{waiter}/recheck", follow_redirects=False)
    assert r.status_code == 303 and "msg=recheck_failed" in r.headers["location"]
    page = client.get(r.headers["location"])
    assert page.status_code == 200 and "확인하지 못했습니다" in page.text


def test_recheck_form_is_not_nested(client, env, monkeypatch, fake):  # noqa: F811
    from html.parser import HTMLParser

    blocker, waiter = _mainci_blocker(env, monkeypatch, fake)
    html = client.get(f"/personal/tasks/{waiter}").text

    class P(HTMLParser):
        depth = 0
        found = False
        nested = False

        def handle_starttag(self, tag, attrs):
            if tag == "form":
                self.depth += 1
                if self.depth > 1:
                    self.nested = True
                if dict(attrs).get("action", "").endswith("/recheck"):
                    self.found = True

        def handle_endtag(self, tag):
            if tag == "form":
                self.depth -= 1

    p = P()
    p.feed(html)
    assert p.found and not p.nested
