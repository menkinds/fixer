"""Home on the phone, and the apps stage between GitHub and PR. DOM checks only (no browser in CI)."""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from app import flow, github
from tests.test_flow_edges import sql
from tests.test_mcp_dispatch import client, env, hook, make  # noqa: F401

BASE = (Path(__file__).resolve().parent.parent / "synology/app/templates/base.html").read_text(encoding="utf-8")
NS = "{http://www.w3.org/2000/svg}"
REPOS = ",".join(f"menkinds/app{i:02d}" for i in range(15))


def phone_svg(html):
    return "<svg" + html.split('<svg class="flowsvg phone"')[1].split("</svg>")[0] + "</svg>"


def test_title_legend_panel_and_toggle_are_gone(client, env):
    html = client.get("/").text
    assert 'id="apps-slot"' not in html and 'id="apps-toggle"' not in html and 'id="flow-legend"' not in html
    assert "작업 흐름 <button" not in html
    assert "#apps-slot" not in BASE and ".appsbtn" not in BASE and "860px" not in BASE


def test_apps_stage_is_between_github_and_pr(client, env):
    html = client.get("/").text
    for svg in (html.split('<svg class="flowsvg phone"')[0], phone_svg(html)):
        i = [svg.index(f'data-node="{k}"') for k in ("repo", "app", "pr", "ci", "merge", "deploy", "mainci")]
        assert i == sorted(i)
        for e in ("edge-repo-app", "edge-app-pr", "edge-pr-ci", "edge-ci-merge", "edge-merge-deploy", "edge-deploy-mainci"):
            assert f'data-edge="{e}"' in svg
    assert flow.EDGE_TO["edge-repo-app"] == "apps" and flow.EDGE_TO["edge-app-pr"] == "pr"


def test_github_is_read_once_and_archived_are_skipped(client, env, monkeypatch):
    monkeypatch.setenv("FIXER_GITHUB_TOKEN", "dummy")
    monkeypatch.setattr(github, "_repo_cache", (0.0, []))
    calls = []

    def fake(method, path, body=None, accept=""):
        calls.append(path)
        return [{"full_name": f"menkinds/g{i}", "archived": i == 0} for i in range(30)]

    monkeypatch.setattr(github, "_request", fake)
    d1 = client.get("/flow.json").json()
    html = client.get("/").text
    assert len(calls) == 1  # one GitHub call (cached 10 minutes), not one per app
    names = {a["repo"] for a in d1["apps"]}
    assert "menkinds/g0" not in names and "menkinds/g1" in names and "menkinds/g0" not in html
    assert set(d1["apps"][0]) == {"repo", "name", "url", "active"} and d1["apps"][0]["name"] == d1["apps"][0]["repo"].split("/")[1]


def test_list_repos_called_once_for_each_state(client, env, monkeypatch):
    monkeypatch.setenv("FIXER_REPOS", REPOS)
    n = []
    monkeypatch.setattr(github, "list_repos", lambda: n.append(1) or [])
    assert len(client.get("/flow.json").json()["apps"]) >= 15
    assert len(n) == 1


def test_app_links_parse_and_url(client, env, monkeypatch):
    assert flow.parse_app_links("a=https://a.example,bad,=x,b=ftp://x,c = http://c.example/p?x=1 ,d=") == {
        "a": "https://a.example", "c": "http://c.example/p?x=1"}
    assert flow.parse_app_links("") == {}
    monkeypatch.setenv("FIXER_REPOS", "menkinds/site")
    monkeypatch.setenv("FIXER_APP_LINKS", "site=https://site.example,oops")
    by = {a["repo"]: a for a in client.get("/flow.json").json()["apps"]}
    assert by["menkinds/site"]["url"] == "https://site.example"
    assert by["menkinds/fixer"]["url"] == "https://github.com/menkinds/fixer"


def test_active_app_is_bright_and_listed_first(client, env):
    tid = make(client, repo="menkinds/zzz-live")
    sql(env, "UPDATE tasks SET status='running' WHERE id=?", tid)
    d = client.get("/flow.json").json()
    assert d["apps"][0]["repo"] == "menkinds/zzz-live" and d["apps"][0]["active"] and not d["apps"][-1]["active"]
    html = client.get("/").text
    assert re.search(r'class="node app live"[^>]*data-repo="menkinds/zzz-live" style="--app-active:1"', html)
    assert 'style="--app-active:0"' in html
    assert "opacity:calc(.45 + .55 * var(--app-active))" in BASE


def test_more_chip_after_4_on_phone_and_12_on_desktop(client, env, monkeypatch):
    monkeypatch.setenv("FIXER_REPOS", REPOS)
    html = client.get("/").text
    desk, ph = html.split('<svg class="flowsvg phone"')[0], phone_svg(html)
    assert len(re.findall(r'class="node app(?: live)?"', desk)) == 12 and len(re.findall(r'class="node app(?: live)?"', ph)) == 4
    for svg, n in ((desk, 5), (ph, 13)):
        more = re.search(r'<a href="/repos"[^>]*><g class="node app more".*?>\+(\d+)<', svg)
        assert more and int(more.group(1)) >= n


def _w(t, fs):
    return sum(fs if ord(c) > 0x2E80 else fs * .6 for c in t)


def test_phone_svg_has_nothing_outside_400_and_taps_are_big(client, env, monkeypatch):
    monkeypatch.setenv("FIXER_REPOS", REPOS)
    html = client.get("/").text
    root = ET.fromstring(phone_svg(html))
    W = float(root.get("viewBox").split()[2])
    assert W == 400
    for e in root.iter():
        t = e.tag.removeprefix(NS)
        if t == "rect":
            x, w = float(e.get("x")), float(e.get("width"))
            assert -0.5 <= x and x + w <= W + 0.5, e.attrib
            if e.get("class") == "hit":
                # 393 px phone: scale .94. App chips are wide and low (two columns), so 32 high is enough there.
                assert w >= 54 and float(e.get("height")) >= (32 if w >= 120 else 44), e.attrib
        elif t == "circle":
            assert float(e.get("cx")) - float(e.get("r")) >= -0.5 and float(e.get("cx")) + float(e.get("r")) <= W + 0.5
        elif t == "text" and e.get("class", "").startswith("nlabel") and "transform" not in e.attrib:
            fs = 17 if "big" in e.get("class") else 13
            w, x = _w(e.text or "", fs), float(e.get("x"))
            lo = x - w / 2 if e.get("text-anchor") == "middle" else x
            assert lo >= -0.5 and lo + w <= W + 0.5, (e.text, lo, w)
    for fixed in ("라라", "모토코", "GitHub", "타치코마", "에르메스"):
        assert f">{fixed}<" in phone_svg(html)


def test_phone_hierarchy_and_order(client, env):
    svg = phone_svg(client.get("/").text)

    def size(key):
        n = re.search(r'data-node="%s".*?<(?:rect class="sq"[^>]*width="(\d+)"|circle class="sq"[^>]*r="([\d.]+)")' % key, svg, re.S)
        return int(n.group(1) or float(n.group(2)) * 2)
    assert size("you") > size("lucy") > size("tasks") and size("tasks") >= 44
    ys = {k: int(re.search(r'data-node="%s".*?class="hit" x="[\d.]+" y="([\d.-]+)"' % k, svg, re.S).group(1))
          for k in ("you", "lucy", "tasks", "lara", "repo", "pr")}
    assert ys["you"] < ys["lucy"] < ys["tasks"] < ys["lara"] < ys["repo"] < ys["pr"]
    assert 'class="shield"' in svg and "회사 → 개인 열람 불가" in svg and 'data-node="deploy"' in svg
    assert svg.count('data-agent="') >= 4  # 루시, 타치코마, 라라, 모토코


def test_phone_css_no_forced_width_and_no_touch_tooltip(client, env):
    assert "@media (hover:none){" in BASE and "#flow-tip{display:none!important}" in BASE
    html = client.get("/").text
    assert 'matchMedia("(hover: hover)")' in html and "user-scalable=no" in html
    assert re.search(r"\.flowsvg\.phone\{display:block;width:100%;height:auto\}", BASE)


def test_question_route_edges_exist(client, env):
    html = client.get("/").text
    for e in ("edge-review", "edge-miu-fixer", "edge-miu-lucy", "edge-you-lucy"):  # 에르메스 -> 미우, 미우 -> FIXER, 미우 -> 루시, 루시 -> 용용
        assert html.count(f'data-edge="{e}"') == 2


def test_phone_app_chips_show_whole_names(client, env, monkeypatch):
    monkeypatch.setenv("FIXER_REPOS", "menkinds/garmin-connect,menkinds/area-checker,menkinds/freellmapi")
    svg = phone_svg(client.get("/").text)
    for name in ("garmin-connect", "area-checker", "freellmapi"):
        assert f">{name}<" in svg


def test_latin_names_are_not_split_mid_word():
    from app import flowsvg
    assert flowsvg._wrap("claudia", 4) == ["claudia"] and flowsvg._wrap("Valerie", 4) == ["Valerie"]
    assert len(flowsvg._wrap("averyverylongname", 4)) == 1 and flowsvg._wrap("averyverylongname", 4)[0].endswith("…")


def _lara_arcs(svg_html, sfx_phone):
    return re.findall(r'<g class="larc( on)?" data-n="(\d)" aria-hidden="true">(.*?)</g>', svg_html)


def test_lara_arcs_count_follows_running_tasks(client, env):
    from app import flowsvg
    for run, want in ((0, 0), (1, 1), (2, 2), (3, 3), (6, 6), (9, 6)):
        out = flowsvg._Svg(set(), {}).lara_arcs(100, 100, 33, min(run, 99))
        on = [(n, body.count("<circle")) for o, n, body in _lara_arcs(out, False) if o]
        assert on == ([(str(want), want)] if want else [])
    state = {"agents": [], "running": [{"agent": "lara"}] * 3 + [{"agent": "talia"}], "open_questions": 0, "escalated": 0}
    assert flowsvg.sub_values(state)["lara-run"] == "3"


def test_lara_arcs_in_both_svgs_no_number_badge_and_text(client, env):
    html = client.get("/").text
    desk, ph = html.split('<svg class="flowsvg phone"')[0], phone_svg(html)
    for svg, r in ((desk, "33"), (ph, "27")):
        assert 'data-sub="lara-run"' not in svg
        assert len(_lara_arcs(svg, False)) == 6 and f'r="{r}"' in svg
        assert not [1 for o, _n, _b in _lara_arcs(svg, False) if o]  # nothing running: no visible arcs
        assert "실행 중 작업" not in svg
    assert re.search(r"\.flowsvg \.larc\.on\{display:inline", BASE)
    assert re.search(r"prefers-reduced-motion: reduce\)\{[^\n]*\.flowsvg \.larc[,{]", BASE)
    assert "pointer-events:none" in BASE.split(".flowsvg .larc{")[1].split("}")[0]


def test_home_legend_block_is_removed_and_flow_stays(client, env):
    r = client.get("/")
    assert r.status_code == 200
    html = r.text
    for gone in ('id="fresh-legend"', 'id="badge-legend"', 'id="flow-note"', "점선 링", "분홍 숫자",
                 "아이콘을 누르면 해당 질문함·화면으로 이동", '"flow-note"', "flegend"):
        assert gone not in html, gone
    assert "flegend" not in BASE and "#flow-note" not in BASE
    assert 'id="flow"' in html and "<svg" in html
    # the inline script must not look up an id that no longer exists
    ids = set(re.findall(r'\bid="([^"]+)"', html))
    for used in re.findall(r'getElementById\("([^"]+)"\)', html):
        assert used in ids, used
    d = client.get("/flow.json").json()
    for k in ("open_questions", "escalated", "scheduler_tick"):
        assert k in d
