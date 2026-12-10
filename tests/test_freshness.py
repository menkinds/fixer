"""Agent freshness: the curve, /flow.json fields, the --fresh variable in the SVG, tooltip, legend."""
import math
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from app import flow
from tests.test_mcp_dispatch import client, env, hook, make  # noqa: F401

H = 3600


@pytest.mark.parametrize("sec,want", [
    (0, 1.0), (H, 1.0), (24 * H, 1 - 0.8 * math.log(24) / math.log(336)), (7 * 24 * H, 1 - 0.8 * math.log(168) / math.log(336)),
    (14 * 24 * H, 0.2), (30 * 24 * H, 0.2), (None, 0.12)])
def test_curve(sec, want):
    assert flow.freshness(sec) == pytest.approx(want)
    assert 0.0 <= flow.freshness(sec) <= 1.0


def test_curve_falls_monotonic():
    v = [flow.freshness(h * H) for h in (1, 2, 6, 24, 72, 168, 335, 336)]
    assert v == sorted(v, reverse=True)


NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def ago(sec):
    return (NOW - timedelta(seconds=sec)).isoformat()


def test_contact_newest_of_two_and_kst_text():
    c = flow.contact_info(ago(5 * 86400), ago(3 * H), False, NOW)
    assert c["last_contact"] == ago(3 * H)  # GBrain time is newer
    assert c["last_contact_text"] == "마지막 접속 3시간 전 (12/10 18:00 KST)"
    assert c["contact_badge"] == "3시간 전"


def test_contact_none_running_and_floor():
    n = flow.contact_info(None, None, False, NOW)
    assert n["freshness"] == 0.12 and n["contact_none"] and n["last_contact"] is None
    assert flow.contact_info(None, None, True, NOW)["freshness"] == 1.0
    assert flow.contact_info(ago(20 * 86400), None, False, NOW)["contact_badge"] == "14일+"
    assert flow.contact_info(ago(30), None, False, NOW)["contact_badge"] == "방금"


def seen(env, agent, sec):
    c = sqlite3.connect(env / "fixer.db")
    c.execute("INSERT OR REPLACE INTO agent_seen (agent, seen_at) VALUES (?, ?)",
              (agent, (datetime.now(timezone.utc) - timedelta(seconds=sec)).isoformat()))
    c.commit()
    c.close()


def node_fresh(html, key):
    m = re.search(rf'data-node="{key}" data-agent="{key}" style="--fresh:([\d.]+)"', html)
    return float(m.group(1)) if m else None


def test_svg_fresh_values_and_flow_json(client, env):
    client.get("/flow.json")
    seen(env, "lara", 300)
    seen(env, "motoko", 3 * 86400)
    d = {a["key"]: a for a in client.get("/flow.json").json()["agents"]}
    assert d["lara"]["freshness"] == 1.0 and d["motoko"]["freshness"] < 0.6
    assert d["tachikoma"]["freshness"] == 0.12 and d["tachikoma"]["last_contact"] is None
    assert "KST" in d["lara"]["last_contact_text"]
    html = client.get("/").text
    assert node_fresh(html, "lara") > node_fresh(html, "motoko") > 0.2
    # no record: 0.12, dashed ring class
    assert node_fresh(html, "kiwi") == 0.12
    assert re.search(r'class="node t3 agent personal nofresh[^"]*clickable" data-node="kiwi"', html)
    assert not re.search(r'nofresh[^"]*" data-node="lara"', html)
    # tooltip: name, role, KST time
    tip = re.search(r"<title>(루시|라라)\n[^<]*\n마지막 접속[^<]*KST\)</title>", html)
    assert tip
    assert 'id="fresh-legend"' in html and "방금" in html and "14일+" in html


def test_running_task_is_full(client, env):
    tid = make(client)
    c = sqlite3.connect(env / "fixer.db")
    c.execute("UPDATE tasks SET status='running' WHERE id=?", (tid,))
    c.commit()
    c.close()
    assert node_fresh(client.get("/").text, "lara") == 1.0


def test_company_agent_ignores_personal_times(client, env):
    client.get("/flow.json")
    seen(env, "lara", 60)  # personal contact must not brighten the company agent
    html = client.get("/").text
    assert node_fresh(html, "motoko") == 0.12 and node_fresh(html, "kusanagi") == 0.12
