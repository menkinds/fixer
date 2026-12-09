import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / "synology/app/templates/base.html"


def test_brand_has_no_pill_background_on_press():
    css = BASE.read_text(encoding="utf-8")
    assert "header a.brand:hover,header a.brand:active{background:transparent}" in css
    rule = re.search(r"header a\.brand\{([^}]*)\}", css).group(1)
    assert "-webkit-tap-highlight-color:transparent" in rule
    assert "padding-left:4px" not in rule
