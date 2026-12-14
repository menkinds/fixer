"""/usage on a phone (scroll container) and stale-series flags."""
import sqlite3

from app import db, usage
from tests.test_mcp_dispatch import client, env, hook  # noqa: F401
from tests.test_scheduler import on, sent  # noqa: F401


def _agent(env, agent, rows):
    c = sqlite3.connect(env / "fixer.db")
    for pct, ago in rows:
        c.execute("INSERT INTO agent_usage (agent, percent_used, recorded_at) VALUES (?, ?, ?)",
                  (agent, pct, db.ts_after(ago)))
    c.commit()
    c.close()


def _two(env):
    _agent(env, "lucy", [(40.0, -3600 * 49)])
    _agent(env, "motoko", [(20.0, -3600 * 2)])


def _card(html, key):
    return html.split(f'data-card="{key}"')[1].split("</div>")[0]


def test_chart_scroll_container(client, env, hook, on):
    sent(client, env, hook, on)
    _two(env)
    t = client.get("/usage").text
    box = t.split('class="chart-scroll"')[1].split("</div>")[0]
    assert "<svg" in box and "</svg>" in box
    assert 'role="group"' in t and "밀어서" not in t
    # the chart must fit the screen: no min-width, no horizontal scroll, no scroll-to-end script
    assert "min-width:720px" not in t and "scrollWidth" not in t and "scrollLeft" not in t
    assert ".chart-scroll{overflow-x:hidden}" in t and 'width="100%"' in t and 'viewBox="0 0 720 280"' in t
    assert "@media (max-width:720px){.chart .axis{font-size:18px}" in t
    assert "pointer:coarse" in t and 'r="12"' in t
    assert '<div class="table-scroll">' in t


def test_last_sample_line_and_stale_badge(client, env, hook, on):
    sent(client, env, hook, on)
    _two(env)
    t = client.get("/usage").text
    old, fresh = _card(t, "lucy"), _card(t, "motoko")
    assert "오래됨" in old and "마지막 표본" in old and "48시간 넘게" in old
    assert "오래됨" not in fresh and "마지막 표본" in fresh


def test_chart_model_stale_threshold(client, env, hook, on):
    sent(client, env, hook, on)
    now = db.parse_ts(db._now()).timestamp()
    _agent(env, "lucy", [(40.0, -3600 * 49)])
    _agent(env, "motoko", [(20.0, -3600 * 47)])
    m = {s["key"]: s for s in usage.chart_model(7, now)["series"]}
    assert m["lucy"]["stale"] and m["lucy"]["age_min"] == 49 * 60
    assert not m["motoko"]["stale"] and m["motoko"]["age_min"] == 47 * 60
    assert m["lucy"]["last_at"].endswith("+00:00")
    assert m["lara-five"]["last_at"] is None and not m["lara-five"]["stale"]


def test_all_ranges_and_empty(client, env, hook, on):
    sent(client, env, hook, on)
    assert "data-empty" in client.get("/usage").text
    _two(env)
    for r in ("1", "7", "30", "bad"):
        assert client.get(f"/usage?range={r}").status_code == 200
