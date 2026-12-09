from pathlib import Path

T = Path(__file__).resolve().parent.parent / "synology/app/templates"


def test_textarea_cannot_be_resized():
    css = (T / "base.html").read_text(encoding="utf-8")
    assert "textarea{min-height:150px;resize:none}" in css


def test_no_template_re_enables_resize():
    for f in T.glob("*.html"):
        text = f.read_text(encoding="utf-8")
        assert "resize:both" not in text and "resize:vertical" not in text, f.name
