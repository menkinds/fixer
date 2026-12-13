import re

from app import events
from tests.test_mcp_dispatch import client, env, hook, make, mcp  # noqa: F401


def rec(kind="other", result="info", note=None, **kw):
    return events.record(kind, result, note=note, notify=False, **kw)


def notes(html):
    return re.findall(r"EVT-\w+", html)


def test_result_filter_matches_count_and_pager(client):
    for i in range(3):
        rec(result="ok", note=f"EVT-ok{i}")
    for i in range(2):
        rec(result="fail", note=f"EVT-bad{i}")
    page = client.get("/events?result=fail").text
    assert sorted(notes(page)) == ["EVT-bad0", "EVT-bad1"]
    assert events.count_events(result="fail") == 2
    assert len(notes(client.get("/events?result=nonsense").text)) == 5  # ignored


def test_kind_and_q_combine_and_unknown_values_are_empty(client):
    rec("pr_merged", "ok", note="EVT-a merged by FIXER")
    rec("pr_merged", "ok", note="EVT-b other")
    rec("ci", "ok", note="EVT-c fixer ci")
    page = client.get("/events?kind=pr_merged&q=fixer").text
    assert notes(page) == ["EVT-a"]
    assert "조건에 맞는 기록이 없습니다" in client.get("/events?kind=nope").text
    assert "조건에 맞는 기록이 없습니다" in client.get("/events?actor=nobody").text
    assert notes(client.get("/events?actor=lucy").text)


def test_percent_and_underscore_match_literally(client):
    rec(note="EVT-p done 50% ok")
    rec(note="EVT-q plain text")
    rec(note="EVT-r a_b")
    rec(note="EVT-s axb")
    assert notes(client.get("/events", params={"q": "%"}).text) == ["EVT-p"]
    assert notes(client.get("/events", params={"q": "a_b"}).text) == ["EVT-r"]


def test_page_three_keeps_filters(client):
    for i in range(230):
        rec("deploy", "fail", note=f"EVT-{i} x")
    rec("ci", "ok", note="EVT-other")
    html = client.get("/events?kind=deploy&result=fail&q=x&page=3").text
    assert len(notes(html)) == 30
    links = re.findall(r'href="([^"]*page[^"]*|/events\?[^"]*)"', html)
    prev = re.search(r'href="([^"]*)" rel="prev"', html).group(1).replace("&amp;", "&")
    assert "kind=deploy" in prev and "result=fail" in prev and "q=x" in prev and links


def test_fail_badge_and_unknown_kind_and_no_filter(client):
    rec("weird_kind", "fail", note="EVT-w")
    rec("pr_merged", "ok", note="EVT-m")
    for _ in range(2):
        rec("other", "info", note="EVT-same")
    html = client.get("/events").text
    assert 'title="weird_kind"' in html and "weird_kind" in html
    assert re.search(r'badge ev-res s-failed[^>]*>.*?실패', html, re.S)
    assert "성공" in html and "PR 병합" in html and "×2" in html
    assert 'role="search"' in html and 'aria-label="종류"' in html
    assert "필터 지우기" not in html
    assert "필터 지우기" in client.get("/events?result=fail").text


def test_empty_without_filter(client):
    html = client.get("/events").text
    assert "empty-state" in html and "기록이 없습니다" in html and "조건에 맞는" not in html


def test_paging_build_keeps_unknown_values():
    from types import SimpleNamespace
    from starlette.datastructures import QueryParams
    from app import paging

    req = SimpleNamespace(query_params=QueryParams("kind=x&zzz=1&q=a%25&page=2"), url=SimpleNamespace(path="/events"))
    pg = paging.build(req, "page", "2", 250)
    assert "zzz=1" in pg["next"] and "kind=x" in pg["next"] and "q=a%25" in pg["next"] and "page=3" in pg["next"]
    assert pg["prev"] == "/events?kind=x&zzz=1&q=a%25"
