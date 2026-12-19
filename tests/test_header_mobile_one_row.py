import re
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "synology/app/templates/base.html").read_text()


def _mobile():
    i = SRC.index("@media(max-width:440px){")
    j = SRC.index("header.scrolled", i)
    return SRC[i:j]


def test_nav_not_forced_to_own_row():
    assert "flex:1 0 100%" not in _mobile()


def test_nowrap_on_header_and_nav():
    m = _mobile()
    assert "flex-wrap:nowrap" in m
    assert re.search(r"header\{[^}]*flex-wrap:nowrap", m)
    assert re.search(r"\.hnav\{[^}]*flex-wrap:nowrap", m)


def test_scroll_fallback_hidden_scrollbar():
    m = _mobile()
    assert "overflow-x:auto" in m
    assert "scrollbar-width:none" in m
    assert "::-webkit-scrollbar{display:none}" in m


def test_mobile_button_width_small():
    m = _mobile()
    widths = [int(x) for x in re.findall(r"a\.ib(?:\.on)?\{[^}]*?min-width:(\d+)px", m)]
    assert widths and max(widths) <= 32
