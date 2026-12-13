import re

import pytest

from tests.test_mcp_dispatch import LARA, LUCY, client, env, hook, make, mcp  # noqa: F401
from tests.test_owner_questions import ask  # noqa: F401
from tests.test_flow import WH_SECRET, webhook_on, wh  # noqa: F401
from tests.test_telegram import on, tg  # noqa: F401

TABS = ("hermes", "muse", "lucy", "owner")


def tab_counts(html):
    out = {}
    for m in re.finditer(r'<a href="/questions\?to=(\w+)[^"]*"[^>]*aria-label="([^"]+)"[^>]*><svg.*?</svg> <span class="qn">(\d+)</span>', html):
        out[m.group(1)] = (m.group(2), int(m.group(3)))
    return out


def list_items(html):
    return html.count('<div class="card">')


@pytest.mark.parametrize("view", ["", "&view=archive"])
@pytest.mark.parametrize("to", TABS)
def test_tab_count_equals_list_items(client, on, tg, to, view):
    q1, q2 = ask(client, title="첫째"), ask(client, title="둘째")
    client.post(f"/questions/owner/{q1['id']}/answer", data={"answer": "OK"})
    for t in TABS:
        for v in ("", "&view=archive"):
            html = client.get(f"/questions?to={t}{v}").text
            name, n = tab_counts(html)[t]
            assert n == list_items(html), (t, v)
            assert name.endswith(f"({n})")


def test_tabs_have_aria_label_with_name_and_count(client, on, tg):
    ask(client)
    html = client.get("/questions?to=lucy").text
    tabs = tab_counts(html)
    assert tabs["owner"] == ("용용이 답할 질문 (1)", 1)
    assert tabs["lucy"][0] == "루시가 답할 질문 (0)" and tabs["hermes"][0] == "에르메스가 답한 질문 (0)"
    assert 'data-tip="용용이 답할 질문 (1)"' in html


def test_empty_tab_shows_reason_and_archive_link(client):
    html = client.get("/questions?to=lucy").text
    assert 'class="empty-state"' in html and "열린 질문 없음" in html
    assert 'href="/questions?to=lucy&view=archive"' in html
    html = client.get("/questions?to=lucy&view=archive").text
    assert "보관된 질문 없음" in html and 'href="/questions?to=lucy"' in html
