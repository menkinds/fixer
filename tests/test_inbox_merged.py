import re

from app import db
from tests.test_mcp_dispatch import client, env, hook  # noqa: F401


def _cards(html):
    return re.findall(r'class="card"><a href="/(personal|company)/tasks/', html)


def test_merged_inbox_and_lane_select(client):
    db.create_task("personal", "P-ONE", "", "", None, "", "", "")
    db.create_task("company", "C-ONE", "", "", None, "", "", "")
    both = client.get("/inbox").text
    assert "P-ONE" in both and "C-ONE" in both
    assert sorted(_cards(both)) == ["company", "personal"]
    assert 'href="/inbox?l=personal"' in both and 'href="/inbox?l=company"' in both
    pers = client.get("/inbox?l=personal").text
    assert "P-ONE" in pers and "C-ONE" not in pers
    comp = client.get("/inbox?l=company").text
    assert "C-ONE" in comp and "P-ONE" not in comp
    assert "P-ONE" in client.get("/inbox?l=bogus").text  # unknown lane = merged


def test_header_has_one_inbox_link(client):
    html = client.get("/questions").text
    head = html[html.index("<header>"):html.index("</header>")]
    assert 'href="/inbox"' in head
    assert 'href="/personal"' not in head and 'href="/company"' not in head
