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
    for e in ("you-lucy", "lucy-fixer", "tachi-personal", "tachi-company", "agents-repo", "repo-app", "app-pr", "pr-deploy", "review"):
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
    assert "edge-pr-deploy" in client.get("/flow.json").json()["active_edges"]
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
