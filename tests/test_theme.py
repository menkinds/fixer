import re
from pathlib import Path

from tests.test_attachments import client, env  # noqa: F401

APP = Path(__file__).resolve().parent.parent / "synology/app"
PAGES = ["/", "/inbox", "/questions", "/events", "/repos", "/usage", "/hermes"]


def _lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


def _ratio(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + .05) / (lb + .05)


def test_pages_load_theme(client):
    css = client.get("/static/theme.css")
    assert css.status_code == 200 and "--neon-cyan:#00f0ff" in css.text and "--bg:#07060d" in css.text
    for p in PAGES:
        r = client.get(p, follow_redirects=True)
        assert r.status_code == 200, p
        assert '/static/theme.css' in r.text, p
        assert 'content="#07060d"' in r.text, p


def test_no_light_colors_or_scheme_switch():
    for f in list((APP / "templates").glob("*.html")) + [APP / "flowsvg.py"]:
        t = f.read_text(encoding="utf-8")
        for bad in ("#fff", "#f4f5f9", "#2f7df6", "prefers-color-scheme"):
            assert bad not in t.lower(), (f.name, bad)
        assert not re.search(r"#[0-9a-fA-F]{6}\b", t.replace('content="#07060d"', "")), f.name


def test_theme_classes_manifest_and_contrast():
    css = (APP / "static/theme.css").read_text()
    for c in (".neon-panel", ".neon-text", ".scanlines", "clip-path", "--dur-fast:120ms", "--mono"):
        assert c in css, c
    assert "prefers-reduced-motion:reduce" in css
    assert '"theme_color": "#07060d"' in (APP / "static/manifest.webmanifest").read_text()
    for fg in ("#e9e6ff", "#8d88aa", "#00f0ff", "#ff3b5c", "#3dffa2"):
        for bg in ("#07060d", "#100e1c"):
            assert _ratio(fg, bg) >= 4.5, (fg, bg)
