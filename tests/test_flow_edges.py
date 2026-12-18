"""Active edges of the home diagram: pure rules, /flow.json, and the number of animated elements in the page."""
import re
import sqlite3
from datetime import datetime, timedelta, timezone

from app import flow, flowsvg
from tests.test_mcp_dispatch import LARA, LUCY, client, env, hook, make  # noqa: F401

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def ago(sec):
    return (NOW - timedelta(seconds=sec)).isoformat()


def sql(env, q, *a):
    c = sqlite3.connect(env / "fixer.db")
    c.execute(q, a)
    c.commit()
    c.close()


def test_tachi_rule():
    assert flow.tachi_active([{"status": "running"}], NOW)
    assert flow.tachi_active([{"status": "queued", "dispatched_at": ago(120)}], NOW)
    assert not flow.tachi_active([{"status": "queued", "dispatched_at": ago(900)}], NOW)
    assert not flow.tachi_active([], NOW)


def test_repo_rule():
    assert flow.repo_active([{"status": "running", "repo": "a/b"}])
    assert flow.repo_active([{"status": "needs_answer", "pr_url": "https://x/pull/1"}])
    assert not flow.repo_active([{"status": "running", "repo": None}])
    assert not flow.repo_active([{"status": "done", "pr_url": "https://x/pull/1"}])


def test_deploy_review_you_lucy_rules():
    assert flow.deploy_active(["review", "deploy_wait"]) and not flow.deploy_active(["ci_wait"])
    assert flow.review_active([{"route_to": "hermes", "pr_url": "https://x/pull/1"}])
    assert not flow.review_active([{"route_to": "hermes", "pr_url": None}])
    assert flow.you_lucy_active(1) and not flow.you_lucy_active(0)
    assert flow.lucy_fixer_active(ago(60), NOW) and not flow.lucy_fixer_active(ago(900), NOW)
    assert not flow.lucy_fixer_active(None, NOW)


def test_failed_recent_rule():
    assert flow.failed_recent([{"status": "failed", "updated_at": ago(600)}], NOW)
    assert not flow.failed_recent([{"status": "failed", "updated_at": ago(7200)}], NOW)


def test_lane_rules_do_not_cross():
    lanes = {"personal": [{"status": "running", "repo": "a/b"}], "company": []}
    e = flow.active_edges(lanes, [], [], 0, None, NOW)
    assert e == sorted(e)
    assert "edge-tachi-personal" in e and "edge-agents-repo" in e and "edge-repo-app" in e and "edge-app-pr" in e
    assert "edge-tachi-company" not in e and "edge-agents-repo-company" not in e


def moving(html):
    """Elements that can move in the desktop SVG: active edge groups, and the spinner and deploy bar when switched on.
    The phone SVG (second) must move the same way: see test_phone_svg_moves_like_desktop."""
    html = html.split('<svg class="flowsvg phone"')[0]
    return len(re.findall(r'class="eg active"', html)) + len(re.findall(r'class="(?:spin|dbar) on"', html))


def test_idle_home_has_nothing_moving(client):
    assert client.get("/flow.json").json()["active_edges"] == []
    html = client.get("/").text
    assert moving(html) == 0
    assert "animateMotion" not in html and "<animate" not in html
    for e in ("you-lucy", "lucy-fixer", "tachi-personal", "tachi-company", "agents-repo", "repo-app", "app-pr", "pr-ci", "ci-merge", "merge-deploy", "deploy-mainci", "review"):
        assert f'data-edge="edge-{e}"' in html and f'id="edge-{e}"' in html


def test_running_personal_task(client, env):
    tid = make(client)
    sql(env, "UPDATE tasks SET status='running' WHERE id=?", tid)
    d = client.get("/flow.json").json()
    assert "edge-tachi-personal" in d["active_edges"] and "edge-tachi-company" not in d["active_edges"]
    html = client.get("/").text
    assert 'class="eg active" data-edge="edge-tachi-personal"' in html
    assert moving(html) == len(d["active_edges"]) + 1  # + spinner on 타치코마
    assert "edge-tachi-company" not in re.findall(r'class="eg active" data-edge="([^"]+)"', html)


def test_company_task_does_not_light_personal(client, env):
    tid = make(client, lane="company", repo="menkinds/x")
    sql(env, "UPDATE tasks SET status='running' WHERE id=?", tid)
    e = client.get("/flow.json").json()["active_edges"]
    assert "edge-tachi-company" in e and "edge-tachi-personal" not in e and "edge-agents-repo" not in e


def test_open_owner_question(client, env):
    client.get("/flow.json")  # creates the database
    sql(env, "INSERT INTO owner_questions (id, title, status, created_at) VALUES ('q1','Which?','open',?)", NOW.isoformat())
    d = client.get("/flow.json").json()
    assert "edge-you-lucy" in d["active_edges"] and "you" in d["wait_nodes"]
    assert 'class="eg active" data-edge="edge-you-lucy"' in client.get("/").text


def test_deploy_wait_stage(client, env):
    tid = make(client)
    sql(env, "INSERT INTO task_pipeline (task_id, stage, stage_since, created_at, updated_at) VALUES (?,?,?,?,?)",
        tid, "deploy_wait", NOW.isoformat(), NOW.isoformat(), NOW.isoformat())
    assert "edge-merge-deploy" in client.get("/flow.json").json()["active_edges"]
    assert 'class="dbar on"' in client.get("/").text


def test_failed_task_marks_agent_red(client, env):
    tid = make(client)
    sql(env, "UPDATE tasks SET status='failed', updated_at=? WHERE id=?", datetime.now(timezone.utc).isoformat(), tid)
    assert client.get("/flow.json").json()["error_nodes"] == ["lara"]
    assert flowsvg  # imported for the render path used by "/"


def test_phone_svg_moves_like_desktop(client, env):
    tid = make(client)
    sql(env, "UPDATE tasks SET status='running' WHERE id=?", tid)
    html = client.get("/").text
    phone = html.split('<svg class="flowsvg phone"')[1]
    assert moving(html) == len(re.findall(r'class="eg active"', phone)) + len(re.findall(r'class="(?:spin|dbar) on"', phone))
    assert 'id="edge-tachi-personal-m"' in phone and 'data-edge="edge-tachi-personal"' in phone


# ---- bottom pipeline: PR -> CI -> 머지 -> 배포 -> 메인 CI ----------------------------------------

PIPE_NODES = ("pr", "ci", "merge", "deploy", "mainci")
PIPE_EDGES = ("edge-pr-ci", "edge-ci-merge", "edge-merge-deploy", "edge-deploy-mainci")


def pipe_row(env, tid, stage, **cols):
    now = datetime.now(timezone.utc).isoformat()
    cols = {"task_id": tid, "stage": stage, "stage_since": now, "created_at": now, "updated_at": now, **cols}
    sql(env, f"INSERT INTO task_pipeline ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", *cols.values())


def test_pipeline_nodes_and_edges_in_both_svgs(client):
    html = client.get("/").text
    desktop, phone = html.split('<svg class="flowsvg phone"')
    for svg in (desktop, phone):
        for k in PIPE_NODES:
            assert f'data-node="{k}"' in svg
        for e in PIPE_EDGES:
            assert f'data-edge="{e}"' in svg
        assert "edge-pr-deploy" not in svg
    for t in ("CI", "머지", "메인 CI"):
        assert f">{t}</text>" in desktop and f">{t}</text>" in phone
    assert flow.EDGE_TO["edge-pr-ci"] == "ci" and flow.EDGE_TO["edge-ci-merge"] == "merge"
    assert flow.EDGE_TO["edge-merge-deploy"] == "deploy" and flow.EDGE_TO["edge-deploy-mainci"] == "mainci"


def test_each_pipeline_edge_follows_its_stage(client, env):
    for n, (stage, cols, want) in enumerate((
            ("ci_wait", {}, {"edge-pr-ci"}),
            ("ci_wait", {"ci_result": "green"}, {"edge-pr-ci", "edge-ci-merge"}),
            ("deploy_wait", {}, {"edge-merge-deploy"}),
            ("mainci_wait", {}, {"edge-deploy-mainci"}))):
        tid = make(client)
        pipe_row(env, tid, stage, **cols)
        got = set(client.get("/flow.json").json()["active_edges"]) & set(PIPE_EDGES)
        assert got == want, (stage, got)
        sql(env, "DELETE FROM task_pipeline")
    assert not set(client.get("/flow.json").json()["active_edges"]) & set(PIPE_EDGES)


def test_recent_merge_lights_ci_merge_edge_briefly(client, env):
    tid = make(client)
    pipe_row(env, tid, "deploy_wait", merge_result="merged")
    assert "edge-ci-merge" in client.get("/flow.json").json()["active_edges"]
    sql(env, "UPDATE task_pipeline SET updated_at=?", (datetime.now(timezone.utc) - timedelta(seconds=flow.MERGE_SECONDS + 60)).isoformat())
    assert "edge-ci-merge" not in client.get("/flow.json").json()["active_edges"]


def test_dbar_follows_the_edge_into_deploy(client, env):
    tid = make(client)
    pipe_row(env, tid, "ci_wait")
    assert 'class="dbar on"' not in client.get("/").text
    sql(env, "UPDATE task_pipeline SET stage='deploy_wait'")
    assert 'class="dbar on"' in client.get("/").text


def test_pipeline_red_states(client, env):
    for stage, cols, node in (("ci_wait", {"ci_result": "red"}, "ci"), ("review", {"ci_result": "timeout"}, "ci"),
                              ("mainci_wait", {"main_ci_result": "red"}, "mainci"),
                              ("done", {"main_ci_result": "timeout"}, "mainci"),
                              ("deploy_wait", {"merge_result": "failed"}, "merge"),
                              ("deploy_wait", {"deploy_result": "failed"}, "deploy"),
                              ("review", {"deploy_result": "timeout"}, "deploy")):
        tid = make(client)
        sql(env, "DELETE FROM task_pipeline")
        pipe_row(env, tid, stage, **cols)
        assert client.get("/flow.json").json()["error_nodes"] == [node], (stage, cols)


def test_pipeline_red_is_limited_and_skips_finished_rows(client, env):
    tid = make(client)
    pipe_row(env, tid, "done", ci_result="red")
    assert client.get("/flow.json").json()["error_nodes"] == []
    sql(env, "UPDATE task_pipeline SET stage='ci_wait'")
    assert client.get("/flow.json").json()["error_nodes"] == ["ci"]
    sql(env, "UPDATE task_pipeline SET updated_at=?", (datetime.now(timezone.utc) - timedelta(seconds=flow.ERROR_SECONDS + 60)).isoformat())
    assert client.get("/flow.json").json()["error_nodes"] == []
    assert flow.pipe_errors([], NOW) == set()


def test_red_pipeline_node_is_painted_and_json_has_no_task_text(client, env):
    tid = make(client)
    pipe_row(env, tid, "ci_wait", ci_result="red", note="secret note", test_summary="secret summary")
    html = client.get("/").text
    assert len(re.findall(r'class="node t4 repo[^"]* err" data-node="ci"', html)) == 2
    assert "secret" not in client.get("/flow.json").text


def _boxes(svg, keys):
    out = {}
    for k in keys:
        m = re.search(r'data-node="%s">.*?<rect class="hit" x="([\d.-]+)" y="([\d.-]+)" width="([\d.]+)" height="([\d.]+)"' % k, svg, re.S)
        out[k] = tuple(float(v) for v in m.groups())
    return out


def test_pipeline_nodes_do_not_overlap_and_stay_in_one_row(client):
    html = client.get("/").text
    desktop, phone = html.split('<svg class="flowsvg phone"')
    for svg, width in ((desktop, 960), (phone, 400)):
        b = _boxes(svg, PIPE_NODES)
        xs = [b[k][0] for k in PIPE_NODES]
        assert xs == sorted(xs) and len({b[k][1] for k in PIPE_NODES}) == 1
        for a, c in zip(PIPE_NODES, PIPE_NODES[1:]):
            assert b[a][0] + b[a][2] <= b[c][0], (a, c)  # hit rects do not touch
        assert b["pr"][0] >= 0 and b["mainci"][0] + b["mainci"][2] <= width
        assert all(w >= 54 and h >= 44 for _, _, w, h in b.values())
        # the apps panel ends above the row
        panel = re.search(r'<rect class="panel apps" x="[\d.]+" y="([\d.]+)" width="[\d.]+" height="([\d.]+)"', svg)
        assert float(panel.group(1)) + float(panel.group(2)) < b["pr"][1]
