"""Same-site check on UI form POSTs and HTML error pages for browsers."""
import pytest
from fastapi.testclient import TestClient

from app import db
from app.app import create_app
from tests.test_mcp_dispatch import LUCY, client, env, hook, make  # noqa: F401

HTML = {"Accept": "text/html"}


def routes(tid):
    t = f"/personal/tasks/{tid}"
    return [
        "/personal/tasks", t, f"{t}/priority", f"{t}/attachments", f"{t}/attachments/x/delete", f"{t}/approve",
        f"{t}/approve-merge", f"{t}/status", f"{t}/recheck", f"{t}/resend", "/questions/owner/q1/answer",
        "/questions/owner-task/t1/answer", "/questions/lucy/q1/answer", "/repos",
    ]


ROUTE_COUNT = 14


@pytest.mark.parametrize("idx", range(ROUTE_COUNT))
@pytest.mark.parametrize("headers", [{"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}])
def test_cross_site_post_is_refused(client, idx, headers):
    tid = make(client)
    before = db.get_task(tid)
    url = routes(tid)[idx]
    r = client.post(url, headers=headers, data={"title": "x", "status": "closed"}, follow_redirects=False)
    assert r.status_code == 403
    r = client.post(url, headers={**headers, **HTML}, data={"title": "x"}, follow_redirects=False)
    assert r.status_code == 403 and "잘못된 요청입니다." in r.text and "Traceback" not in r.text
    assert db.get_task(tid) == before


@pytest.mark.parametrize("headers", [{}, {"Origin": "http://testserver"}, {"Sec-Fetch-Site": "same-origin"},
                                     {"Sec-Fetch-Site": "same-site"}, {"Sec-Fetch-Site": "none"}])
def test_same_site_post_is_allowed(client, headers):
    tid = make(client)
    r = client.post(f"/personal/tasks/{tid}/priority", headers=headers, data={"priority": "top"}, follow_redirects=False)
    assert r.status_code == 303
    assert db.get_task(tid)["priority"] == "top"


def test_approve_merge_cross_origin_changes_nothing(client):
    tid = make(client)
    r = client.post(f"/personal/tasks/{tid}/approve-merge", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post(f"/personal/tasks/{tid}/approve-merge", headers={"Origin": "http://testserver"},
                    follow_redirects=False)
    assert r.status_code != 403


def test_missing_task_shows_html_page_for_browsers_and_json_otherwise(client):
    r = client.get("/personal/tasks/does-not-exist", headers=HTML)
    assert r.status_code == 404
    assert "찾는 화면이나 작업이 없습니다" in r.text and 'href="/inbox"' in r.text
    r = client.get("/personal/tasks/does-not-exist", headers={"Accept": "application/json"})
    assert r.status_code == 404 and r.json() == {"detail": "Not Found"}


def test_back_link_only_for_local_referer(client):
    r = client.get("/personal/tasks/nope", headers={**HTML, "Referer": "http://testserver/inbox?l=personal"})
    assert 'href="/inbox?l=personal"' in r.text and "이전 화면" in r.text
    r = client.get("/personal/tasks/nope", headers={**HTML, "Referer": "https://evil.example/x"})
    assert "이전 화면" not in r.text
    r = client.get("/personal/tasks/nope", headers={**HTML, "Referer": "//evil.example/x"})
    assert "이전 화면" not in r.text


def test_api_and_mcp_errors_unchanged_even_for_html_accept(client):
    plain = client.get("/api/tasks")
    html = client.get("/api/tasks", headers=HTML)
    assert plain.status_code == 401 and html.status_code == 401
    assert html.content == plain.content and html.headers.get("www-authenticate") == plain.headers.get("www-authenticate")
    m1 = client.post("/mcp", json={})
    m2 = client.post("/mcp", json={}, headers=HTML)
    assert m1.status_code == m2.status_code and m1.content == m2.content
    assert m1.headers.get("www-authenticate") == m2.headers.get("www-authenticate")


def test_server_error_page_hides_details(env, monkeypatch):
    app_client = TestClient(create_app(), raise_server_exceptions=False)
    tid = make(app_client)

    def boom(_):
        raise RuntimeError("secret-detail /srv/path")

    monkeypatch.setattr(db, "get_task", boom)
    r = app_client.get(f"/personal/tasks/{tid}", headers=HTML)
    assert r.status_code == 500
    assert "서버에서 문제가 생겼습니다" in r.text
    assert "secret-detail" not in r.text and "Traceback" not in r.text and "/srv/path" not in r.text
    r = app_client.get(f"/personal/tasks/{tid}")
    assert r.status_code == 500 and "secret-detail" not in r.text


def test_validation_error_shows_400_style_page(client):
    r = client.post("/agents/abc/revoke", headers=HTML)
    assert r.status_code == 422 and "요청을 처리하지 못했습니다." in r.text
    r = client.post("/agents/abc/revoke")
    assert r.status_code == 422 and "detail" in r.json()
