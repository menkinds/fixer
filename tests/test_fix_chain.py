"""A fix task (fix_pr N) is not blocked by the PRs of its own fix chain; unrelated open PRs still block it."""
import pytest

from app import automerge, db, github, tachikoma
from tests.test_mcp_dispatch import env, hook  # noqa: F401

A = "menkinds/a"
PR_N = f"https://github.com/{A}/pull/135"


@pytest.fixture
def gh(monkeypatch, env):  # noqa: F811
    monkeypatch.setenv("FIXER_GITHUB_TOKEN", "fake-gh")
    state = {"prs": {135: {"head_ref": "feat-x", "base_ref": "main"}}, "closed": []}

    def get_pr(repo, n):
        return {"state": "open", "merged": False, "mergeable_state": "clean", "head_sha": "s", "draft": False,
                "node_id": "n", **state["prs"][n]}

    monkeypatch.setattr(github, "get_pr", get_pr)
    monkeypatch.setattr(github, "close_pr", lambda repo, n, comment: state["closed"].append((repo, n, comment)))
    return state


def _open_pr(pr_url, fix_pr=None, status="done", base=None):
    t = db.create_task("personal", f"t-{pr_url[-3:]}", triage="now", repo=A, fix_pr=fix_pr)
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status=?, job_id='jz', pr_url=? WHERE id=?", (status, pr_url, t["id"]))
    automerge._open_row(db.get_task(t["id"]), "jz", "x")
    return db.get_task(t["id"])


def _fixer(fix_pr="135"):
    t = db.create_task("personal", "redo", triage="now", repo=A, fix_pr=fix_pr, base="feat-x")
    return db.get_task(t["id"])


def test_a_stacked_pr_on_head_branch_does_not_block(gh):
    gh["prs"][136] = {"head_ref": "fix-1", "base_ref": "feat-x"}
    _open_pr(f"https://github.com/{A}/pull/136")  # another task's PR, based on PR N's head branch
    me = _fixer()
    assert automerge.repo_wait(me) is None
    assert "쌓인" in automerge.fix_skip(me)["chain"]


def test_b_older_pr_of_same_fix_pr_does_not_block(gh):
    gh["prs"][136] = {"head_ref": "fix-1", "base_ref": "main"}  # not stacked: only the same fix_pr links it
    _open_pr(f"https://github.com/{A}/pull/136", fix_pr="135")
    me = _fixer()
    assert automerge.repo_wait(me) is None
    assert "이전 수정" in automerge.fix_skip(me)["chain"]


def test_c_unrelated_open_pr_still_blocks(gh):
    gh["prs"][140] = {"head_ref": "other", "base_ref": "main"}
    _open_pr(f"https://github.com/{A}/pull/140")
    _open_pr(f"https://github.com/{A}/pull/141", fix_pr="999")  # other fix chain
    gh["prs"][141] = {"head_ref": "o2", "base_ref": "main"}
    wait = automerge.repo_wait(_fixer())
    assert wait and "PR이 아직 열려" in wait["reason"]


def test_c2_github_error_means_not_in_chain(gh, monkeypatch):
    _open_pr(f"https://github.com/{A}/pull/136")
    monkeypatch.setattr(github, "get_pr", lambda *a: (_ for _ in ()).throw(github.GitHubError("x")))
    assert automerge.repo_wait(_fixer())


def test_d_superseded_pr_is_closed_pr_n_and_others_stay(gh):
    gh["prs"][136] = {"head_ref": "fix-1", "base_ref": "feat-x"}
    gh["prs"][140] = {"head_ref": "other", "base_ref": "main"}
    old = _open_pr(f"https://github.com/{A}/pull/136", fix_pr="135")
    _open_pr(PR_N)  # PR N itself, review stage
    _open_pr(f"https://github.com/{A}/pull/140")  # unrelated
    me = _fixer()
    closed = automerge.supersede_chain(me)
    assert closed == [f"https://github.com/{A}/pull/136"]
    assert gh["closed"] == [(A, 136, f"Superseded by FIXER task {me['id']}")]
    assert automerge.get_row(old["id"])["pr_state"] == "closed"
    conn = db.connect()
    try:
        n = conn.execute("SELECT COUNT(*) FROM events WHERE kind='pr_closed' AND task_id=?", (old["id"],)).fetchone()[0]
    finally:
        conn.close()
    assert n == 1


def test_d2_running_older_task_is_not_closed(gh):
    _open_pr(f"https://github.com/{A}/pull/136", fix_pr="135", status="running")
    assert automerge.supersede_chain(_fixer()) == [] and gh["closed"] == []


def test_dispatch_pass_closes_old_pr_and_sends(gh, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    _open_pr(f"https://github.com/{A}/pull/136", fix_pr="135")
    me = _fixer()
    with db.immediate() as conn:
        conn.execute("UPDATE tasks SET status='approved' WHERE id=?", (me["id"],))
    tachikoma.run_pass()
    assert gh["closed"] and gh["closed"][0][1] == 136
    assert db.get_task(me["id"])["dispatch_status"] != "waiting_repo"
