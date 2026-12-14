from pathlib import Path

from tests.test_mcp_dispatch import LUCY, client, env, hook, make, mcp  # noqa: F401
from tests.test_question_badge import lara_question
from tests.test_questions import on  # noqa: F401


def test_badge_json_basics(client, env, hook, on):
    r = client.get("/badge.json")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.headers["cache-control"] == "no-store"
    assert r.json() == {"questions": "", "n": 0}


def test_badge_json_lane_and_evil(client, env, hook, on):
    lara_question(client, hook, 2, lane="personal")
    assert client.get("/badge.json?lane=company").json()["n"] == 0
    assert client.get("/badge.json?lane=personal").json()["n"] == 2
    r = client.get("/badge.json?lane=evil")
    assert r.status_code == 200 and r.json()["n"] >= 2


def test_badge_json_has_no_question_text(client, env, hook, on):
    lara_question(client, hook, 1)
    r = client.get("/badge.json")
    assert "Q1" not in r.text
    assert set(r.json()) == {"questions", "n"}


def test_badge_not_a_lane_and_flow_json_works(client):
    assert client.get("/badge.json").json().keys() == {"questions", "n"}
    assert client.get("/flow.json").status_code == 200


def test_banner_and_script_once_on_every_page(client):
    for url in ("/", "/inbox", "/personal", "/questions", "/events", "/hermes", "/nope-lane"):
        html = client.get(url, headers={"Accept": "text/html"}).text
        assert html.count('id="live-banner"') == 1, url
        assert 'role="alert" hidden' in html, url
        assert html.count("window.fixerLive = ") == 1, url
        assert "연결이 끊겼어요. 로그인이 만료됐을 수 있어요." in html


def test_script_text_rules(client):
    html = client.get("/inbox").text
    assert 'redirect: "manual"' in html
    assert "fails >= 2" in html
    assert "visibilityState" in html
    assert "30000" in html


def test_home_poll_reports_and_has_no_empty_catch(client):
    html = client.get("/").text
    assert "catch(function () {})" not in html.replace(" ", "").replace("catch(function(){})", "catch(function () {})")
    assert "live.report(false)" in html
    assert 'redirect: "manual"' in html


def test_new_items_bar_modes(client):
    assert 'mode = "bar"' in client.get("/inbox").text
    assert 'mode = "bar"' in client.get("/questions").text
    assert 'mode = "poll"' in client.get("/events").text
    agents = (Path(__file__).parent.parent / "synology/app/templates/agents.html").read_text()
    assert "{% block livemode %}off{% endblock %}" in agents  # /agents needs the owner login
    assert 'mode = "home"' in client.get("/").text
