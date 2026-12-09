from pathlib import Path

BASE = (Path(__file__).resolve().parents[1] / "synology/app/templates/base.html").read_text()


def test_global_focus_ring():
    assert ":focus-visible{outline:2px solid var(--focus)" in BASE


def test_button_states():
    assert "button:active" in BASE and "button:disabled" in BASE


def test_reduced_motion_crossfade():
    i = BASE.index("prefers-reduced-motion:reduce")
    assert "transition-duration:.15s!important" in BASE[i:i + 200]


def test_nav_links_one_line():
    assert "header a,.tabs a,.qtabs a,.pg-btn{white-space:nowrap}" in BASE


def test_no_overflow_x_hidden_added():
    assert "overflow-x:hidden" not in BASE
