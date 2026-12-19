from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "synology/app/templates/base.html"


def test_active_nav_icon_shows_no_text_label():
    css = BASE.read_text(encoding="utf-8")
    assert "a.ib.on::before" not in css
    assert "a.ib.on::after" not in css
