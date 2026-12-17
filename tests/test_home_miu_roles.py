"""Home flow diagram shows the current roles: 미우 first handler (green, usage badge), 루시 final decision."""
import re

from app import db
from tests.test_home_phone import BASE, phone_svg
from tests.test_mcp_dispatch import client, env, hook, make  # noqa: F401


def both(html):
    return (html.split('<svg class="flowsvg phone"')[0], phone_svg(html))


def miu_badge(svg):
    m = re.search(r'<g class="sub( off)?" data-sub="miu-use">.*?<text[^>]*>(.*?)</text>', svg)
    assert m, "miu-use badge missing"
    return bool(m.group(1)), m.group(2)


def test_new_subtitles_and_no_old_text(client, env):
    html = client.get("/").text
    assert "질문 2차" not in html
    for svg in both(html):
        assert "대장 · 최종 판단" in svg and "뮤즈 · 1차 처리" in svg
        assert "못 풀면 미우에게" in svg and "못 풀면 루시에게" not in svg


def test_miu_badge_hidden_without_report_and_shown_with_one(client, env):
    for svg in both(client.get("/").text):
        assert miu_badge(svg)[0] is True  # off
    assert client.get("/flow.json").json()["muse_usage_percent"] is None
    db.record_agent_usage("muse", 43.6, "free weekly")
    flow = client.get("/flow.json").json()
    assert flow["muse_usage_percent"] == 43.6
    assert not any(a["key"] == "muse" for a in flow["agents"])  # no fake card
    for svg in both(client.get("/").text):
        assert miu_badge(svg) == (False, "44%")


def test_new_edges_in_both_layouts(client, env):
    html = client.get("/").text
    for e in ("edge-review", "edge-miu-fixer", "edge-miu-lucy", "edge-you-lucy"):
        assert html.count(f'data-edge="{e}"') == 2
    for svg in both(html):
        assert "에스컬레이션" in svg


def test_miu_uses_green_variable(client, env):
    assert re.search(r"--miu:var\(--neon-green\)", (open("synology/app/static/theme.css", encoding="utf-8").read()))
    assert re.search(r'\[data-node=miu\] \.sq\{stroke:var\(--miu\)\}', BASE)
    assert re.search(r'\.sub\[data-sub=miu-use\] circle\{[^}]*var\(--miu\)', BASE)
    assert 'miu-use"] = d.muse_usage_percent' in client.get("/").text or "muse_usage_percent" in client.get("/").text
