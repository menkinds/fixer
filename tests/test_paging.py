import re

import pytest

from app import db, events, paging
from tests.test_mcp_dispatch import LARA, LUCY, client, env, hook, make, mcp  # noqa: F401


def titles(html):
    return re.findall(r"EVT-(\d+)", html)


def add_events(n, task_id=None):
    for i in range(n):
        events.record("other", "info", note=f"EVT-{i}", task_id=task_id, notify=False)


def text_of(html):
    m = re.search(r'class="pg-text"[^>]*>(\d+) / (\d+)<', html)
    return (int(m.group(1)), int(m.group(2))) if m else None


def test_clamp_boundaries():
    assert paging.clamp(1, 0) == (1, 1, 0)
    assert paging.clamp(1, 100) == (1, 1, 0)
    assert paging.clamp(1, 101) == (1, 2, 0)
    assert paging.clamp(2, 101) == (2, 2, 100)
    assert paging.clamp(2, 200) == (2, 2, 100)
    assert paging.clamp(3, 201)[:2] == (3, 3)


@pytest.mark.parametrize("raw", [None, "", "abc", "0", "-3", "1.5", " "])
def test_parse_page_bad_values_give_first(raw):
    assert paging.parse_page(raw) == 1


def test_events_101_items_two_pages_newest_first(client):
    add_events(101)
    p1 = client.get("/events").text
    assert len(titles(p1)) == 100 and titles(p1)[0] == "100" and "EVT-0<" not in p1
    assert text_of(p1) == (1, 2)
    assert 'href="/events?page=2"' in p1 and 'data-lucide="chevron-right"' in p1
    assert 'rel="prev"' not in p1
    p2 = client.get("/events?page=2").text
    assert titles(p2) == ["0"] and text_of(p2) == (2, 2)
    assert 'rel="next"' not in p2 and 'href="/events"' in p2 and 'data-lucide="chevron-left"' in p2


def test_events_exactly_100_is_one_page(client):
    add_events(100)
    html = client.get("/events").text
    assert len(titles(html)) == 100 and text_of(html) is None
    assert len(titles(client.get("/events?page=2").text)) == 100  # clamped to the last page


@pytest.mark.parametrize("raw,expect", [("abc", "100"), ("0", "100"), ("-1", "100"), ("99", "0"), ("2", "0")])
def test_events_invalid_page_is_clamped(client, raw, expect):
    add_events(101)
    assert titles(client.get(f"/events?page={raw}").text)[0] == expect


def test_events_filter_plus_page(client):
    tid = make(client)
    add_events(101, task_id=tid)
    add_events(5)
    p = client.get(f"/events?task={tid}&page=2").text
    assert titles(p) == ["0"] and text_of(p) == (2, 2)
    assert f"task={tid}&amp;page=" not in p and f'href="/events?task={tid}"' in p  # prev link keeps the filter
    assert text_of(client.get("/events?task=" + tid).text) == (1, 2)
    assert text_of(client.get("/events").text) == (1, 2)  # 106 events
    assert len(titles(client.get("/events").text)) == 100


def test_lane_section_101_tasks_two_pages_and_filter(client):
    for i in range(101):
        t = db.create_task("personal", f"T{i:03d}")
        with db.immediate() as c:  # set triage by SQL so that no task is dispatched
            c.execute("UPDATE tasks SET triage=? WHERE id=?", ("now" if i % 2 else "later", t["id"]))
    html = client.get("/personal").text
    assert len(re.findall(r'class="card"[^>]*><a href="/personal/tasks/', html)) == 100 and "T000<" not in html and "(101)" in html
    assert text_of(html) == (1, 2) and "page_inbox=2" in html
    p2 = client.get("/personal?page_inbox=2").text
    assert re.findall(r"T\d{3}", p2) == ["T000"] and text_of(p2) == (2, 2)
    # filter: 50 "now" tasks fit one page; the page value is clamped
    f = client.get("/personal?p=now&page_inbox=5").text
    assert len(re.findall(r'class="card"[^>]*><a href="/personal/tasks/', f)) == 50 and text_of(f) is None and "(50)" in f
    # tab links drop the page
    assert 'href="/inbox?l=personal&amp;p=now"' in p2
    assert len(re.findall(r'class="card"[^>]*><a href="/personal/tasks/', client.get("/personal?page_inbox=zzz").text)) == 100
    # company lane is separate
    assert "T000" not in client.get("/company").text


def test_lane_archived_list_pages(client):
    for i in range(101):
        t = db.create_task("personal", f"A{i:03d}")
        with db.immediate() as c:
            c.execute("UPDATE tasks SET status='archived' WHERE id=?", (t["id"],))
    html = client.get("/personal?page_archived=2").text
    assert re.findall(r"A\d{3}", html) == ["A000"] and text_of(html) == (2, 2)


def test_owner_questions_pages(client):
    for i in range(101):
        db.create_owner_question(f"OQ{i:03d}", None, None, None, None)
    p1 = client.get("/questions?to=owner").text
    assert len(re.findall(r"OQ\d{3}", p1)) == 100 and "OQ000<" not in p1 and text_of(p1) == (1, 2)
    assert "용용이 답할 질문 (101)" in p1
    p2 = client.get("/questions?to=owner&page=2").text
    assert re.findall(r"OQ\d{3}", p2) == ["OQ000"] and "to=owner" in p2
    assert len(re.findall(r"OQ\d{3}", client.get("/questions?to=owner&page=-4").text)) == 100


def test_pager_markup_is_inline_svg_and_narrow_safe(client):
    add_events(101)
    html = client.get("/events").text
    assert "<svg" in html.split('class="pager"')[1] and ".pg-btn{" in html and "min-width:44px" in html


def test_question_pager_keeps_tab_and_badge_matches_list(client):
    for i in range(101):
        db.create_owner_question(f"OQ{i:03d}", None, None, None, None)
    p1 = client.get("/questions?to=owner").text
    assert 'href="/questions?to=owner&amp;page=2"' in p1 or 'href="/questions?to=owner&page=2"' in p1
    assert 'rel="next"' in p1 and "to=lucy&amp;page" not in p1 and "to=lucy&page" not in p1
    assert 'data-qbadge>9+<' in p1 and "용용이 답할 질문 (101)" in p1
