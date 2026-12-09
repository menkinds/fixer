from pathlib import Path

T = Path(__file__).resolve().parent.parent / "synology/app/templates"


def test_home_declares_noscroll_body():
    assert "{% block bodyclass %}noscroll{% endblock %}" in (T / "home.html").read_text(encoding="utf-8")


def test_base_locks_scroll_only_for_noscroll():
    css = (T / "base.html").read_text(encoding="utf-8")
    assert '<body class="{% block bodyclass %}{% endblock %}">' in css
    assert "body.noscroll{overflow:hidden" in css or "body.noscroll{overflow:hidden" in css.replace(",", ",")
    for other in ("lane.html", "task.html", "new.html"):
        assert "noscroll" not in (T / other).read_text(encoding="utf-8")
