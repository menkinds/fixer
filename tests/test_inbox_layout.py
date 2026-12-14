"""작업함 검색줄·버튼 줄 정렬 CSS/마크업 확인."""
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "synology" / "app" / "templates"


def test_search_row_css_sizes_controls():
    css = (APP / "base.html").read_text(encoding="utf-8")
    assert ".rsearch{display:flex;flex-wrap:wrap" in css
    assert ".rsearch select{flex:0 1 180px;width:auto" in css
    assert ".rsearch button,.rsearch .pg-btn{min-width:44px;min-height:44px;margin-top:0" in css
    assert ".pri-menu button{margin-top:0" in css


def test_new_task_buttons_in_aligned_row():
    html = (APP / "lane.html").read_text(encoding="utf-8")
    assert '<div class="newacts">' in html
    assert ".newacts .btn{margin-top:0" in (APP / "base.html").read_text(encoding="utf-8")
