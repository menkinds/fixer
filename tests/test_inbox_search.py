import re

from app import db
from tests.test_mcp_dispatch import client, env, hook  # noqa: F401


def _titles(html):
    return re.findall(r'class="card"[^>]*><a href="/(?:personal|company)/tasks/[^"]+">\s*([^\n<]+)', html)


def _mk(title, repo=None, lane="personal", extra=None):
    t = db.create_task(lane, title, "", "", repo, "", "", "", extra_repos=extra or [])
    return t


def test_q_matches_title_repo_any_case(client):
    _mk("Fix Docker build")
    _mk("Other", "menkinds/docker-tools")
    _mk("Unrelated")
    html = client.get("/inbox?q=DOCKER").text
    assert "Fix Docker build" in html and "Other" in html and "Unrelated" not in html
    assert "'DOCKER'" in html and "2건" in html


def test_q_matches_id_prefix(client):
    t = _mk("Plain")
    _mk("Another")
    html = client.get("/inbox?q=" + t["id"][:8]).text
    assert "Plain" in html and "Another" not in html


def test_q_percent_and_underscore_are_literal(client):
    _mk("100% done")
    _mk("snake_case name")
    _mk("plain words")
    pct = client.get("/inbox?q=%25").text
    assert "100% done" in pct and "plain words" not in pct and "snake_case" not in pct
    und = client.get("/inbox?q=_").text
    assert "snake_case name" in und and "plain words" not in und and "100% done" not in und


def test_long_q_is_cut_not_error(client):
    _mk("a" * 100)
    r = client.get("/inbox?q=" + "a" * 300)
    assert r.status_code == 200
    assert "a" * 100 in r.text


def test_repo_filter_exact_and_extra(client):
    _mk("MAIN", "menkinds/fixer")
    _mk("EXTRA", "menkinds/other", extra=["menkinds/fixer"])
    _mk("OLD", "menkinds/fixer-old")
    html = client.get("/inbox?repo=menkinds/fixer").text
    assert "MAIN" in html and "EXTRA" in html and "OLD" not in html
    assert "OLD" in client.get("/inbox?repo=not-a-repo").text  # bad form is ignored


def test_pager_keeps_q_and_repo(client):
    for i in range(250):
        _mk(f"bulk {i}", "menkinds/fixer")
    _mk("nomatch", "menkinds/fixer")
    html = client.get("/inbox?q=bulk&repo=menkinds/fixer").text
    assert "250건" in html
    links = re.findall(r'href="([^"]*page_[a-z]+=[^"]*)"', html)
    assert links and all("q=bulk" in x and "repo=menkinds%2Ffixer" in x for x in links)
    p2 = client.get("/inbox?q=bulk&repo=menkinds/fixer&page_inbox=2").text
    assert 'page_inbox=3' in p2 and "q=bulk" in p2


def test_empty_state_and_hidden_sections(client):
    _mk("Something")
    html = client.get("/inbox?q=zzzz").text
    assert "조건에 맞는 작업이 없습니다" in html
    assert 'id="sec-' not in html


def test_search_form_and_links_keep_values(client):
    _mk("Linked", "menkinds/fixer", lane="company")
    html = client.get("/inbox?l=company&p=now&q=link&sort=priority").text
    assert 'role="search"' in html and 'aria-label="제목·저장소·번호 검색"' in html and 'aria-label="저장소"' in html
    assert '<option value="">모든 저장소</option>' in html
    for name in ("l", "sort"):
        assert f'<input type="hidden" name="{name}"' in html
    hrefs = re.findall(r'href="(/inbox[^"]*)"', html)
    assert any(h.startswith("/inbox?l=personal") and "q=link" in h for h in hrefs)
    assert any("p=later" in h and "q=link" in h and "l=company" in h for h in hrefs)
    assert any("sort=priority" not in h and "q=link" in h for h in hrefs)  # sort toggle and clear link
    assert client.get("/company?q=link").status_code == 200
