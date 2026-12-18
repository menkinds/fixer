import json
import re
import logging
import threading
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

APP_DIR = Path(__file__).resolve().parent.parent / "synology" / "app"

from app import db, flow, lucy_webhook, scheduler, tachikoma
from app.app import create_app
from tests.test_mcp_dispatch import (HOOK_SECRET, LARA, LUCY, MOTOKO, FakeHook, client, env, hook, make, mcp,  # noqa: F401
                                      row)

PR = "https://github.com/menkinds/fixer/pull/40"
WH_SECRET = "fake-webhook-secret-WWW555"
GB_TOKEN = "fake-gbrain-agents-GGG777"


@pytest.fixture
def wh():
    h = FakeHook(body=b"{}")
    yield h
    h.close()


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")


def webhook_on(monkeypatch, wh):
    monkeypatch.setenv("FIXER_LUCY_WEBHOOK_URL", wh.url)
    monkeypatch.setenv("FIXER_LUCY_WEBHOOK_SECRET", WH_SECRET)


def end_job(client, hook, on, summary="Done. Opened PR.", **extra):
    tid = make(client)
    tachikoma.run_pass()
    hook.jobs["job-1"] = (200, {"status": "done", "pr_url": PR, "summary": summary, **extra})
    scheduler.poll_once()
    return tid


# ---- webhook ---------------------------------------------------------------

def test_webhook_off_makes_no_call(client, env, hook, wh, on):
    end_job(client, hook, on)
    assert wh.calls == []


def test_webhook_off_with_questions(client, env, hook, wh, on, monkeypatch):
    monkeypatch.setenv("FIXER_LUCY_WEBHOOK_URL", wh.url)  # secret missing: off
    end_job(client, hook, on, summary="x\n\n## 질문\n1. Which one?")
    assert wh.calls == []


def test_webhook_one_value_warns_once_no_secret(client, env, hook, wh, on, monkeypatch, caplog):
    monkeypatch.setenv("FIXER_LUCY_WEBHOOK_SECRET", WH_SECRET)
    with caplog.at_level(logging.DEBUG):
        end_job(client, hook, on)
    warns = [r for r in caplog.records if "webhook is off" in r.getMessage()]
    assert len(warns) == 1 and WH_SECRET not in caplog.text and wh.calls == []


def test_webhook_done_with_pr_posts_once(client, env, hook, wh, on, monkeypatch):
    webhook_on(monkeypatch, wh)
    tid = end_job(client, hook, on)
    assert len(wh.calls) == 1
    c = wh.calls[0]
    assert c["auth"] == f"Bearer {WH_SECRET}"
    b = c["body"]
    assert b["event"] == "job_ended" and b["status"] == "done" and b["pr_url"] == PR
    assert b["task_id"] == tid and b["lane"] == "personal" and b["job_id"] == "job-1" and b["title"] == "Fix it"
    assert b["questions"] == [] and b["summary"] == "Done. Opened PR."
    assert set(b) == {"event", "task_id", "title", "lane", "job_id", "status", "pr_url", "summary", "questions",
                    "event_type", "rules_failed", "detail", "event_id"}
    # a second apply for the same job id sends nothing
    task = db.get_task(tid)
    scheduler.apply_job({**task, "job_id": "job-1"}, hook.jobs["job-1"][1], scheduler.load_settings())
    assert len(wh.calls) == 1


def test_webhook_two_questions(client, env, hook, wh, on, monkeypatch):
    webhook_on(monkeypatch, wh)
    tid = end_job(client, hook, on, summary="Stopped.\n\n## 질문\n1. First?\n2. Second?")
    assert [c["body"]["event"] for c in wh.calls] == ["job_ended", "question_asked", "question_asked"]
    b = wh.calls[0]["body"]
    assert b["status"] == "needs_answer"
    assert [q["text"] for q in b["questions"]] == ["First?", "Second?"]
    stored = {q["id"] for q in db.list_questions("open")}
    assert {q["id"] for q in b["questions"]} == stored and row(env, tid)["status"] == "needs_answer"


def test_webhook_summary_capped_and_scrubbed(client, env, hook, wh, on, monkeypatch):
    webhook_on(monkeypatch, wh)
    end_job(client, hook, on, summary=("a" * 1600) + HOOK_SECRET)
    s = wh.calls[0]["body"]["summary"]
    assert len(s) == 1500 and HOOK_SECRET not in s


def test_webhook_500_still_saves_and_hides_secret(client, env, hook, on, monkeypatch, caplog):
    bad = FakeHook(status=500, body=b"{}")
    try:
        webhook_on(monkeypatch, bad)
        with caplog.at_level(logging.DEBUG):
            tid = end_job(client, hook, on, summary="x\n\n## 질문\n1. Q one?\n2. Q two?")
        assert len(bad.calls) == 3  # job_ended + 2 question_asked, each tried once
        assert row(env, tid)["status"] == "needs_answer" and len(db.list_questions("open")) == 2
        assert WH_SECRET not in caplog.text and bad.url not in caplog.text
    finally:
        bad.close()


def test_webhook_timeout_still_saves(client, env, hook, on, monkeypatch, caplog):
    class Slow(BaseHTTPRequestHandler):
        def do_POST(self):
            time.sleep(1.5)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("FIXER_LUCY_WEBHOOK_URL", f"http://127.0.0.1:{srv.server_port}/w")
        monkeypatch.setenv("FIXER_LUCY_WEBHOOK_SECRET", WH_SECRET)
        monkeypatch.setattr(lucy_webhook, "TIMEOUT", 0.3)
        with caplog.at_level(logging.DEBUG):
            tid = end_job(client, hook, on, summary="x\n\n## 질문\n1. Q?")
        assert row(env, tid)["status"] == "needs_answer" and len(db.list_questions("open")) == 1
        assert WH_SECRET not in caplog.text
    finally:
        srv.shutdown()
        srv.server_close()


# ---- flow.json, cards, last_seen --------------------------------------------

def test_flow_json_open_and_shape(client, env):
    r = client.get("/flow.json")
    assert r.status_code == 200
    d = r.json()
    assert [a["name"] for a in d["agents"]] == ["루시", "라라", "모토코", "타치코마"]
    assert {"running", "open_questions", "escalated", "scheduler_tick", "glow"} <= set(d)
    by = {a["key"]: a for a in d["agents"]}
    assert by["motoko"]["usage"]["text"] == "러너 연결 전"
    for tok in (LUCY, LARA, MOTOKO, HOOK_SECRET):
        assert tok not in r.text
    assert "prompt" not in r.text


def test_flow_running_has_no_prompt(client, env, hook, on):
    tid = make(client, prompt="SECRET-PROMPT-BODY")
    tachikoma.run_pass()
    d = client.get("/flow.json").json()
    assert [set(t) for t in d["running"]] == [{"id", "title", "lane", "agent"}]
    assert d["running"][0]["agent"] == "lara" and "lara" in d["glow"]
    assert "SECRET-PROMPT-BODY" not in json.dumps(d) and tid


def test_open_questions_and_confirm_glow(client, env, hook, on):
    end_job(client, hook, on, summary="x\n\n## 질문\n1. Q?")
    d = client.get("/flow.json").json()
    assert d["open_questions"] == 1 and "inbox" in d["glow"]
    qid = db.list_questions("open")[0]["id"]
    assert mcp(client, LUCY, "answer_question", id=qid, action="escalate")[0] == 200
    d = client.get("/flow.json").json()
    assert d["escalated"] == 1 and "you" in d["glow"] and d["open_questions"] == 0


@pytest.mark.parametrize("token,agent", [(LUCY, "lucy"), (LARA, "lara"), (MOTOKO, "motoko")])
def test_last_seen_api_and_mcp(client, env, token, agent):
    assert agent not in db.agents_seen()
    assert client.get("/api/tasks", params={"lane": "personal" if agent != "motoko" else "company"},
                      headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert agent in db.agents_seen()
    c = db.connect()
    c.execute("DELETE FROM agent_seen")
    c.commit()
    c.close()
    assert mcp(client, token, "list_tasks")[0] == 200
    assert agent in db.agents_seen()
    cards = {a["key"]: a for a in client.get("/flow.json").json()["agents"]}
    assert cards[agent]["active"] is True and cards[agent]["last_seen"]


def test_bad_token_not_seen(client, env):
    client.get("/api/tasks", params={"lane": "personal"}, headers={"Authorization": "Bearer nope"})
    assert db.agents_seen() == {}


def test_tick_marks_tachikoma(client, env, hook):
    assert "tachikoma" not in db.agents_seen()
    scheduler.tick()
    assert "tachikoma" in db.agents_seen()
    d = client.get("/flow.json").json()
    assert d["scheduler_tick"] and "tachi" in d["glow"]


# ---- report_usage -----------------------------------------------------------

def test_report_usage_lucy_and_card(client, env):
    code, out = mcp(client, LUCY, "report_usage", agent="lucy", percent_used=42.5, plan_note="Max plan")
    assert code == 200 and out["percent_used"] == 42.5 and out["recorded_at"]
    lucy = {a["key"]: a for a in client.get("/flow.json").json()["agents"]}["lucy"]["usage"]
    assert lucy["percent"] == 42.5 and lucy["note"] == "Max plan" and lucy["recorded_at"] == out["recorded_at"]
    assert "42.5%" in client.get("/").text


def test_report_usage_rejects_lane_tokens_and_bad_values(client, env):
    assert mcp(client, LARA, "report_usage", percent_used=10)[0] == 403
    assert mcp(client, MOTOKO, "report_usage", percent_used=10)[0] == 403
    assert db.latest_agent_usage("lucy") is None
    assert mcp(client, LUCY, "report_usage", percent_used=101)[0] == 400
    assert mcp(client, LUCY, "report_usage", percent_used="x")[0] == 400
    assert mcp(client, LUCY, "report_usage", agent="lara", percent_used=5)[0] == 400


def test_lara_usage_card(client, env):
    from app import usage
    usage.record({"five_util": 0.37, "five_reset": 1796187000, "seven_util": 0.1, "seven_reset": None}, "j")
    lara = {a["key"]: a for a in client.get("/flow.json").json()["agents"]}["lara"]["usage"]
    assert lara["percent"] == 37 and "KST" in lara["reset"]
    empty = {a["key"]: a for a in client.get("/flow.json").json()["agents"]}["lucy"]["usage"]
    assert empty["percent"] is None and empty["text"] == "기록 없음"


# ---- GBrain agent list ------------------------------------------------------

class Gb(BaseHTTPRequestHandler):
    seen: list = []
    reply = b""

    def do_GET(self):
        Gb.seen.append((self.path, self.headers.get("Authorization")))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(Gb.reply)

    def log_message(self, *a):
        pass


@pytest.fixture
def gb(monkeypatch):
    Gb.seen = []
    flow.reset_cache()
    srv = HTTPServer(("127.0.0.1", 0), Gb)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("FIXER_GBRAIN_URL", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setenv("FIXER_GBRAIN_AGENTS_TOKEN", GB_TOKEN)
    monkeypatch.setenv("FIXER_GBRAIN_TOKEN", "must-not-be-sent")
    monkeypatch.setattr(flow, "_kick_refresh", lambda: None)  # a page never calls GBrain; tests refresh by hand
    yield
    srv.shutdown()
    srv.server_close()
    flow.reset_cache()


def test_gbrain_agents_used(client, env, gb):
    Gb.reply = json.dumps({"agents": [{"name": "Lucy", "profile_summary": "리뷰어", "last_used": "2026-12-05T01:00:00+00:00"},
                                      {"name": "Zed", "profile_summary": "extra"}]}).encode()
    assert flow.refresh_gbrain()
    d = client.get("/flow.json").json()
    assert Gb.seen == [("/api/agents", f"Bearer {GB_TOKEN}")]
    assert [a["name"] for a in d["agents"]] == ["Lucy", "Zed"]
    assert d["agents"][0]["key"] == "lucy" and d["agents"][0]["last_used_text"].endswith("KST")
    assert d["agents"][0]["profile_summary"] == "리뷰어" and d["agents"][1]["last_used_text"] == ""
    assert "must-not-be-sent" not in json.dumps(Gb.seen)


def test_gbrain_bad_body_falls_back(client, env, gb):
    Gb.reply = b'{"agents": "nope"}'
    assert not flow.refresh_gbrain()
    assert [a["name"] for a in client.get("/flow.json").json()["agents"]] == ["루시", "라라", "모토코", "타치코마"]


ERR = "GBrain 에이전트 목록을 불러오지 못해 기본 카드를 보여요."
BUILTIN = ["루시", "라라", "모토코", "타치코마"]


def _cards(html):
    return re.findall(r"<h3>(.*?)</h3>", html)


def _main(html):
    return html.split("<main")[1].split("</main>")[0].lower()


def test_timeout_value_is_15s():
    assert flow.GBRAIN_TIMEOUT == 15.0


def test_gbrain_timeout_keeps_builtin_with_error_line(client, env, gb, monkeypatch):
    calls = []

    def boom(req, timeout=None):
        calls.append(timeout)
        raise TimeoutError("slow")

    monkeypatch.setattr(flow.urllib.request, "urlopen", boom)
    assert not flow.refresh_gbrain()
    for _ in range(2):
        html = client.get("/").text
        assert ERR in html and _cards(html) == BUILTIN
    assert calls == [15.0]  # the pages made no call
    assert flow._cache["agents"] is None
    assert "업데이트" not in _main(html) and "update" not in _main(html)


def test_gbrain_bad_body_error_line(client, env, gb):
    Gb.reply = b"not json"
    assert not flow.refresh_gbrain()
    html = client.get("/").text
    assert ERR in html and _cards(html) == BUILTIN
    assert len(Gb.seen) == 1


def test_gbrain_recovers_after_failure(client, env, gb):
    Gb.reply = b"not json"
    flow.refresh_gbrain()
    assert ERR in client.get("/").text
    Gb.reply = json.dumps({"agents": [{"name": "pantry"}]}).encode()
    assert flow.refresh_gbrain()
    html = client.get("/").text
    assert ERR not in html and _cards(html) == ["pantry"]


def test_gbrain_failure_keeps_last_good_list(client, env, gb):
    Gb.reply = json.dumps({"agents": [{"name": "pantry"}]}).encode()
    assert flow.refresh_gbrain()
    Gb.reply = b"not json"
    assert not flow.refresh_gbrain()
    html = client.get("/").text
    assert _cards(html) == ["pantry"] and ERR not in html


def test_gbrain_live_list_pantry_kiwi_no_error(client, env, gb):
    Gb.reply = json.dumps({"agents": [{"name": n, "profile_summary": "x"} for n in ("Lucy", "pantry", "kiwi")]}).encode()
    flow.refresh_gbrain()
    html = client.get("/").text
    assert _cards(html) == ["Lucy", "pantry", "kiwi"] and ERR not in html
    client.get("/")
    assert len(Gb.seen) == 1  # pages never call GBrain


def test_restart_renders_from_database(client, env, gb):
    Gb.reply = json.dumps({"agents": [{"name": "pantry"}]}).encode()
    flow.refresh_gbrain()
    flow.reset_cache()  # a restart: memory is empty, the database row stays
    assert _cards(client.get("/").text) == ["pantry"]
    assert len(Gb.seen) == 1


def test_home_does_not_wait_for_slow_gbrain(client, env, monkeypatch):
    monkeypatch.setenv("FIXER_GBRAIN_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("FIXER_GBRAIN_AGENTS_TOKEN", GB_TOKEN)
    flow.reset_cache()
    started = threading.Event()

    def slow(req, timeout=None):
        started.set()
        time.sleep(5)
        raise TimeoutError("slow")

    monkeypatch.setattr(flow.urllib.request, "urlopen", slow)
    client.get("/")  # warm up: the first request builds the app
    t0 = time.monotonic()
    html = client.get("/").text
    took = time.monotonic() - t0
    assert took < 0.3 and _cards(html) == BUILTIN
    assert started.wait(2)  # the refresh runs in the background
    flow.reset_cache()


def test_error_line_absent_when_gbrain_not_configured(client, env, monkeypatch):
    monkeypatch.delenv("FIXER_GBRAIN_URL", raising=False)
    monkeypatch.delenv("FIXER_GBRAIN_AGENTS_TOKEN", raising=False)
    flow.reset_cache()
    html = client.get("/").text
    assert ERR not in html and _cards(html) == BUILTIN


# ---- home HTML --------------------------------------------------------------

def test_home_html_structure(client, env):
    html = client.get("/").text
    assert html.index("<svg class=\"flowsvg\"") < html.index('class="gcards"')  # cards live in the modal after the diagram
    for name in ("루시", "라라", "모토코", "타치코마"):
        assert name in html
    assert 'data-lucide="bot"' in html and 'data-lucide="signpost"' in html
    assert "var(--ok)" in html and "prefers-reduced-motion" in html and "/static/theme.css" in html
    assert "href=\"/inbox?l=personal\"" in html and "href=\"/inbox?l=company\"" in html


def test_header_brand_is_home_link_and_nav_is_icon_only(client, env):
    html = client.get("/personal").text
    head = re.search(r"<header[^>]*>(.*?)</header>", html, re.S).group(1)
    assert re.search(r'<a href="/" class="brand"[^>]*>FIXER</a>', head)
    assert ">홈<" not in head
    for href, name in (("/inbox", "작업함"), ("/questions", "질문함")):
        a = re.search(r'<a href="%s"[^>]*>(.*?)</a>' % href, head, re.S)
        assert a and f'aria-label="{name}"' in a.group(0)
        assert "<svg" in a.group(1) and name not in re.sub(r"<[^>]+>", "", a.group(1))


def test_home_has_no_space_picker_but_keeps_agents_and_header_links(client, env):
    html = client.get("/").text
    assert "공간을 고르세요" not in html
    assert "homebtns" not in html
    assert "에이전트" in html and 'id="agent-cards"' in html
    assert "<header>" not in html  # the home page has no header
    svg = _svg(html)
    for href in ("/inbox?l=personal", "/inbox?l=company", "/questions", "/events", "/repos", "/usage", "/hermes"):
        assert f'<a href="{href}"' in svg  # each icon opens a header tab


def test_home_agents_are_circles_and_lanes_share_one_level(client, env):
    svg = _svg(client.get("/").text)
    assert re.search(r'<circle class="sq" [^>]*/>', svg) and svg.count('class="node t3 agent') >= 7
    for m in re.finditer(r'<g class="node t3 agent.*?</g>', svg, re.S):
        assert '<circle class="sq"' in m.group(0) and '<rect class="sq"' not in m.group(0)
    # both lanes use the same panel width and x, and both feed the repo spine
    panels = re.findall(r'<rect class="panel (personal|company)" x="(\d+)" y="[\d.]+" width="(\d+)"', svg)
    assert len(panels) == 2 and len({w for _, _, w in panels}) == 1 and panels[0][1] != panels[1][1]
    assert svg.count('class="edge personal"') == 2 and svg.count('class="edge company"') == 2


# ---- hierarchy diagram ------------------------------------------------------

FIXED_NAMES = ["라라", ">V<", "탈리아", "키위", "레베카", "모토코", "바토"]


def _svg(html):
    return html.split('<svg class="flowsvg"')[1].split("</svg>")[0]


def test_flow_diagram_tiers_and_nodes(client, env):
    html = client.get("/").text
    svg = _svg(html)
    for label in ("주인", "대장", "운영", "에이전트", "저장소·배포", "개인", "회사"):
        assert f">{label}</text>" in svg
    for name in FIXED_NAMES + ["YongJin", "루시", "FIXER", "작업함", "질문함", "문서함", "타치코마", ">GitHub<", ">PR<", ">배포<"]:
        assert name in svg
    assert 'data-lucide' not in svg and "nas-runner" in svg  # nas-runner stays in the tooltip
    # the question route is shown only by the edge animation: no legend chips, no title bar
    assert "chip" not in svg and "질문 → 에르메스" not in svg
    assert 'id="flow-legend"' not in html and "질문 → 에르메스" not in html and "<h2" not in html.split('class="fx home"')[1].split("agent-modal")[0]
    assert 'href="/hermes"' in svg and 'data-node="hermes"' in svg and "루시 검토" not in svg
    assert "[확인]" not in svg and "루시 웹훅" not in svg and "업스트림" not in svg
    assert 'data-node="repo"' in svg and 'data-node="tachi"' in svg
    # one personal and one company group, company agents only in the company group
    assert svg.index('class="ptitle personal"') < svg.index('data-node="lara"') < svg.index('class="ptitle company"') < svg.index('data-node="motoko"')
    assert "flowsvg wide" not in html and "flowsvg narrow" not in html


def test_flow_diagram_uses_agent_data_source_without_duplicates(client, env, gb):
    Gb.reply = json.dumps({"agents": [{"name": "Lucy"}, {"name": "Lara"}, {"name": "탈리아"}, {"name": "Runner"},
                                      {"name": "krista", "group": "sub"}, {"name": "Motoko", "group": "company"},
                                      {"name": "바토", "group": "company"}, {"name": "Odd", "group": "weird"}]}).encode()
    flow.refresh_gbrain()
    svg = _svg(client.get("/").text)
    assert "Runner" in svg and "krista" in svg
    for key in ("lara", "talia", "motoko", "bato"):
        assert svg.count(f'data-node="{key}"') == 1
    assert svg.count("data-node=\"lucy\"") == 1
    # legacy names stay out; fixed nodes (키위 등) may still show. company group -> 회사 panel, else 개인
    assert "쿠사나기" not in svg and "Codex" not in svg
    split = svg.index('class="ptitle company"')
    for key in ("lara", "talia", "runner", "krista", "odd"):
        assert svg.index(f'data-node="{key}"') < split
    for key in ("motoko", "bato"):
        assert svg.index(f'data-node="{key}"') > split


def test_flow_diagram_badges_and_company_pages(client, env, hook, on):
    svg = _svg(client.get("/").text)
    assert 'data-sub="inbox-q"' in svg and 'data-sub="confirm-n"' in svg and 'data-sub="lara-run"' not in svg
    assert 'data-sub="hermes-q"' in svg
    for path in ("/company", "/company/new", "/questions"):
        html = client.get(path).text
        assert '<svg class="flowsvg"' not in html
        for name in ("라라", "탈리아", "키위", "레베카", "Codex", "쿠사나기"):
            assert f"<h3>{name}</h3>" not in html and f'data-node="' not in html


def test_hermes_node_glows_and_counts_questions_it_holds(client, env):
    from app import flowsvg
    q = db.create_lucy_question("personal", "lara", "쉬운 질문", "", None, None, None)
    conn = db.connect()
    conn.execute("UPDATE questions SET route_to = 'hermes' WHERE id = ?", (q["id"],))
    conn.commit()
    conn.close()
    d = client.get("/flow.json").json()
    assert d["hermes_questions"] == 1 and "hermes" in d["glow"]
    assert flowsvg.sub_values(d)["hermes-q"] == "1"


def test_flow_diagram_lines_are_orthogonal():
    from app import flowsvg
    st = {"agents": [], "running": [], "open_questions": 0, "escalated": 0, "glow": []}
    svg = str(flowsvg.render(st))
    import re as _re
    for d in _re.findall(r'class="edge[^"]*"[^>]* d="([^"]+)"', svg):
        assert not _re.search(r"[CcSsQqAa]", d)


# ---- agent cards: hidden by default, opened from the flow diagram ------------

def _tags(html, tag):
    return re.findall(r"<%s\b[^>]*>" % tag, html)


def test_agent_panel_hidden_by_default_and_all_cards_hidden(client, env):
    html = client.get("/").text
    assert 'id="agent-panel"' not in html
    m = re.search(r'<div id="agent-modal"[^>]*>', html)
    assert m and " hidden" in m.group(0)
    d = re.search(r'<div[^>]*id="agent-dialog"[^>]*>', html).group(0)
    assert 'role="dialog"' in d and 'aria-modal="true"' in d and "aria-label=" in d
    # modal comes after the diagram; no inline panel above it
    assert html.index('id="flow"') < html.index('id="agent-modal"')
    cards = [t for t in _tags(html, "article") if "gcard" in t]
    assert cards and all(" hidden" in t for t in cards)


def test_each_clickable_node_has_a_matching_card_and_is_keyboard_ready(client, env):
    html = client.get("/").text
    nodes = re.findall(r'<g class="node[^"]*clickable"[^>]*>', html)
    assert nodes
    agents = set()
    for n in nodes:
        assert 'tabindex="0"' in n and 'role="button"' in n and 'aria-expanded="false"' in n
        agents.add(re.search(r'data-agent="([^"]+)"', n).group(1))
    idents = set(re.findall(r'<article class="gcard[^"]*"[^>]*data-ident="([^"]+)"', html))
    assert agents <= idents
    assert {"lucy", "lara", "tachikoma", "motoko", "v", "bato"} <= agents
    # tap target at least 48 units wide
    assert all(float(w) >= 48 for w in re.findall(r'<rect class="hit"[^>]*width="([\d.]+)"', html))


def test_close_button_and_toggle_script(client, env):
    html = client.get("/").text
    assert 'id="agent-close"' in html and 'data-lucide="x"' in html
    assert 'e.key === "Enter"' in html
    assert 'e.key === "Escape"' in html and "e.target === modal" in html
    assert "opener.focus()" in html and 'document.body.style.overflow = "hidden"' in html
    assert "c.dataset.ident === id" in html          # other agent swaps the card


def test_company_lane_has_no_flow_or_personal_tasks(client, env):
    html = _main(client.get("/company").text)
    assert 'id="agent-panel"' not in html and "<svg class=\"flowsvg\"" not in html and "gcard" not in html


def test_home_script_closes_modal_on_escape(client, env):
    html = client.get("/").text
    # One Escape handler only (the old inline-panel handler is gone).
    assert html.count('e.key === "Escape"') == 1 and "panel.hidden" not in html
    assert "if (modal.hidden) return;" in html
    # Escape closes the modal and returns focus to the node that opened it.
    assert "shown = id; opener = node || opener;" in html
    assert "if (opener && document.contains(opener)) opener.focus();" in html


def test_escalated_task_does_not_count_as_owner_question(client, env):
    """The 용용이 답할 질문 number equals the open owner questions. A stuck escalated task adds nothing."""
    c = db.connect()
    for i in range(5):
        c.execute("INSERT INTO tasks (id, lane, title, status, created_at, updated_at) VALUES (?, 'personal', ?, 'escalated',"
                  " '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')", (f"stuck{i}", f"t{i}"))
    c.commit()
    c.close()
    d = client.get("/flow.json").json()
    assert d["escalated"] == 0 and "you" not in d["glow"]
    assert db.count_owner_questions(("open",)) == d["escalated"]


# ---- home layout and hierarchy ------------------------------------------------

def _node_hrefs(svg):
    """data-node -> href of the <a> that wraps it."""
    return {m.group(2): m.group(1) for m in re.finditer(r'<a href="([^"]+)" aria-label="[^"]*"><g class="node[^"]*" data-node="([^"]+)"', svg)}


def test_every_fixed_node_is_wired_and_has_tooltip_and_aria(client, env):
    svg = _svg(client.get("/").text)
    hrefs = _node_hrefs(svg)
    assert hrefs == {"you": "/questions?to=owner", "tasks": "/inbox", "inbox": "/questions", "docs": "/events", "hermes": "/hermes", "miu": "/questions?to=muse",
                     "usage": "/usage", "repo": "/repos", "pr": "/events", "ci": "/events", "merge": "/events",
                     "deploy": "/events", "mainci": "/events"}
    for key in hrefs:
        node = re.search(r'<a href="[^"]+" aria-label="([^"]+)"><g class="node[^"]*" data-node="%s">(.*?)</g></g></a>' % key, svg, re.S)
        assert node and node.group(1) and "<title>" in node.group(2), key
    # lucy, tachikoma and agents open the agent card (button, not link)
    for key in ("lucy", "tachi", "lara", "motoko"):
        n = re.search(r'<g class="node[^"]*clickable" data-node="%s"[^>]*>' % key, svg).group(0)
        assert 'role="button"' in n and "aria-label=" in n


def test_no_ellipsis_on_fixed_nodes_and_no_dots(client, env):
    svg = _svg(client.get("/").text)
    assert "animateMotion" not in svg and 'class="dot"' not in svg
    assert "…" not in svg
    texts = re.findall(r'<text class="nlabel[^"]*"[^>]*>([^<]*)</text>', svg)
    assert "GitHub 레포" not in texts and "nas-runner" not in texts and {"GitHub", "PR", "CI", "머지", "배포", "메인 CI"} <= set(texts)


def test_agent_names_wrap_to_two_lines():
    from app import flowsvg
    assert flowsvg._wrap("라라") == ["라라"]
    assert len(flowsvg._wrap("아주긴에이전트이름")) == 2
    assert flowsvg._wrap("Code Runner")[0] == "Code"


def test_hierarchy_sizes_and_one_way_divider(client, env):
    svg = _svg(client.get("/").text)
    def size(key):
        n = re.search(r'data-node="%s".*?<(?:rect class="sq"[^>]*width="(\d+)"|circle class="sq"[^>]*r="([\d.]+)")' % key, svg, re.S)
        return int(n.group(1) or float(n.group(2)) * 2)
    assert size("you") >= 1.4 * size("tasks") * 0.9 and size("you") > size("lucy") > size("tasks")
    assert 'data-lucide' not in svg and 'class="shield"' in svg and "회사 → 개인 열람 불가" in svg
    assert 'class="crown"' in svg
    # tier labels are horizontal (no rotation) and tiers are staggered groups
    for m in re.finditer(r'<text class="tier t\d"[^>]*>', svg):
        assert "rotate" not in m.group(0)
    assert re.findall(r'<g class="tg" style="--i:(\d)"', svg) == ["0", "1", "2", "3", "4"]
    # pipeline row: PR -> CI -> 머지 -> 배포 -> 메인 CI, four arrows on one horizontal line (GitHub -> 앱 is one more)
    ys = re.findall(r'class="edge "[^>]*marker-end="url\(#ah\)" d="M[\d.]+,([\d.]+) H[\d.]+"', svg)
    assert len(ys) == 5 and len(set(ys[1:])) == 1 and ys[0] != ys[1]


def test_home_has_no_app_panel_and_no_zoom(client, env):
    html = client.get("/").text
    assert 'id="apps-slot"' not in html and 'id="apps-toggle"' not in html and "user-scalable=no" in html
    css = (APP_DIR / "templates/base.html").read_text()
    assert "320px" not in css.split(".fx.home{")[1].split("}")[0] and "prefers-reduced-motion:reduce" in css
    assert "animateMotion" not in html


def test_shield_and_layout_grid_icons_exist():
    from app.icons import ICONS
    assert "shield" in ICONS and "layout-grid" in ICONS


def _nodes(svg):
    return re.findall(r'data-node="([^"]+)"', svg)


def test_old_and_new_token_names_merge_into_one_node(client, env, gb):
    names = ["runner", "pantry", "claudia", "kiwi", "V", "Valerie", "krista", "motoko", "tachikoma", "lucy", "Lara", "KUSANAGI"]
    Gb.reply = json.dumps({"agents": [{"name": n, "group": "company" if n in ("V", "Valerie", "motoko") else "personal"}
                                      for n in names]}).encode()
    flow.refresh_gbrain()
    html = client.get("/").text
    svg = _svg(html)
    nodes = _nodes(svg)
    for key in ("lara", "motoko", "v", "kiwi", "lucy", "tachi"):
        assert nodes.count(key) == 1, key
    for gone in ("claudia", "valerie", "kusanagi", "codex", "Valerie", "claudia"):
        assert f'data-node="{gone}"' not in svg
    assert "쿠사나기" not in svg and "Codex" not in svg
    assert 'data-node="runner"' in svg and 'data-node="pantry"' in svg and 'data-node="krista"' in svg
    # V is a company agent in GBrain: it sits in the company panel, personal agents never do
    company = svg.split('class="ptitle company"')[1]
    personal = svg.split('class="ptitle company"')[0]
    assert 'data-node="v"' in company and 'data-node="v"' not in personal
    assert 'data-node="lara"' in personal and 'data-node="lara"' not in company
    assert 'data-node="kiwi"' in personal and 'data-node="kiwi"' not in company
    cards = client.get("/flow.json").json()["agents"]
    assert [a["key"] for a in cards].count("lara") == 1 and [a["key"] for a in cards].count("v") == 1


def test_lara_and_v_work_before_and_after_the_token_switch(client, env, gb):
    for names in (["Lara", "V"], ["claudia", "Valerie"], ["lara", "v"]):
        Gb.reply = json.dumps({"agents": [{"name": n} for n in names]}).encode()
        flow.reset_cache()
        assert flow.refresh_gbrain()
        nodes = _nodes(_svg(client.get("/").text))
        assert nodes.count("lara") == 1 and nodes.count("v") == 1


def test_migration_renames_old_agent_values_and_merges(env):
    conn = db.connect()
    conn.execute("INSERT INTO agent_seen (agent, seen_at) VALUES ('claudia', '2026-12-10T10:00:00Z')")
    conn.execute("INSERT INTO agent_seen (agent, seen_at) VALUES ('lara', '2026-12-09T10:00:00Z')")
    conn.execute("INSERT INTO agent_seen (agent, seen_at) VALUES ('Kusanagi', '2026-12-08T10:00:00Z')")
    conn.execute("INSERT INTO agent_seen (agent, seen_at) VALUES ('codex', '2026-12-07T10:00:00Z')")
    for ag in ("claudia", "lara", "Claudia", "kusanagi"):
        conn.execute("INSERT INTO agent_usage (agent, percent_used, recorded_at) VALUES (?, 1, 'x')", (ag,))
    conn.execute("INSERT INTO questions (id, text, agent, lane, created_at, status) VALUES ('q1', 't', 'claudia', 'personal', 'x', 'open')")
    conn.commit()
    assert db.migrate_agent_names(conn) > 0
    assert db.migrate_agent_names(conn) == 0  # idempotent
    seen = {r[0]: r[1] for r in conn.execute("SELECT agent, seen_at FROM agent_seen")}
    assert seen["lara"] == "2026-12-10T10:00:00Z" and seen["v"] == "2026-12-07T10:00:00Z" and "motoko" in seen
    assert not {"claudia", "Kusanagi", "codex"} & set(seen)
    assert conn.execute("SELECT COUNT(*) FROM agent_usage WHERE agent = 'lara'").fetchone()[0] == 3
    assert conn.execute("SELECT agent FROM questions WHERE id = 'q1'").fetchone()[0] == "lara"
    for t, c in (("agent_seen", "agent"), ("agent_usage", "agent"), ("questions", "agent")):
        assert conn.execute(f"SELECT COUNT(*) FROM {t} WHERE lower({c}) IN ('claudia','kusanagi','codex','valerie')").fetchone()[0] == 0
    conn.close()
