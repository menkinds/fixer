import re
from pathlib import Path

from app.icons import NAV_ICONS
from tests.test_mcp_dispatch import client, env, hook  # noqa: F401

PAGES = ["/inbox", "/personal", "/company", "/questions", "/chat", "/events", "/hermes", "/usage", "/repos"]
ORDER = ["/", "/inbox", "/questions", "/chat", "/events", "/hermes", "/usage", "/repos", "/agents", "/settings"]
LABELS = ["작업 흐름", "작업함", "질문함", "대화방", "문서함", "에르메스·미우", "추이", "저장소 설정", "관리자", "설정"]


def header(html):
    return html.split("<header", 1)[1].split("</header>", 1)[0]


def links(h):
    nav = h.split('<nav', 1)[1]
    return re.findall(r'<a href="([^"]+)" class="ib[^"]*"[^>]*aria-label="([^"]+)"', nav)


def test_header_order_and_first_link_home_on_inner_pages(client):
    for url in PAGES:
        r = client.get(url)
        assert r.status_code == 200, url
        h = header(r.text)
        got = links(h)
        assert [g[0] for g in got] == ORDER, url
        assert [re.sub(r" \(.*", "", g[1]) for g in got] == LABELS, url
        assert got[0][0] == "/"
        assert 'class="brand"' in h and 'href="/" class="brand"' in h
        # divider sits between 에르메스 and 추이
        assert h.index("에르메스·미우") < h.index('class="hsep"') < h.index('href="/usage"')


def test_home_has_no_header(client):
    assert "<header" not in client.get("/").text


def test_icons_match_home_and_header(client):
    home = client.get("/").text
    hdr = header(client.get("/inbox").text)
    nav = hdr.split("<nav", 1)[1]
    anchors = re.findall(r'<a href="([^"]+)" class="ib[^"]*".*?</a>', nav, re.S)
    assert len(anchors) == 10
    # compare svg bodies of shared items against home diagram nodes
    from app.icons import ICONS
    for key in ("tasks", "questions", "docs", "hermes", "usage", "repo"):
        body = ICONS[NAV_ICONS[key]]
        assert body in home, key
        assert body in nav, key
    assert NAV_ICONS == {"flow": "activity", "tasks": "list-checks", "questions": "circle-help", "docs": "scroll-text",
                         "hermes": "bot-message-square", "usage": "chart-line", "repo": "github",
                         "admin": "shield", "settings": "settings", "chat": "message-square"}


def test_active_page_and_tooltips(client):
    h = header(client.get("/events").text)
    assert re.search(r'class="ib on" aria-current="page" aria-label="문서함"', h)
    assert h.count('aria-current="page"') == 1
    assert h.count("data-tip=") == 10 and "title=" not in h


def test_css_and_js_rules():
    css = (Path(__file__).resolve().parent.parent / "synology/app/templates/base.html").read_text(encoding="utf-8")
    assert re.search(r"\.qbadge\{[^}]*background:var\(--neon-magenta\)", css)
    assert "header a.ib:focus-visible::after" in css and "header.scrolled" in css
    assert "position:sticky" in css and "}, 500);" in css
