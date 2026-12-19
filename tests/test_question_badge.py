import re

from app import scheduler, tachikoma
from tests.test_mcp_dispatch import LUCY, client, env, hook, make, mcp  # noqa: F401
from tests.test_questions import PR, on  # noqa: F401


def lara_question(client, hook, n, lane="personal"):
    """One task whose job ends with n open questions from Lara."""
    make(client, lane=lane)
    tachikoma.run_pass()
    job = sorted(hook.jobs)[-1] if hook.jobs else "job-1"
    text = "x\n## 질문\n" + "\n".join(f"{i}. Q{i}?" for i in range(1, n + 1))
    hook.jobs[job] = (200, {"status": "done", "pr_url": PR, "summary": text})
    scheduler.poll_once()


def badge(html):
    m = re.search(r'<span class="qbadge" data-qbadge>([^<]*)</span>', html)
    return m.group(1) if m else None


def test_no_badge_when_no_open_questions(client):
    for url in ("/", "/personal", "/company", "/questions", "/events"):
        assert badge(client.get(url).text) is None


def test_badge_counts_both_tabs_on_every_page(client, env, hook, on):
    lara_question(client, hook, 2)
    mcp(client, LUCY, "ask_owner", title="OK?")
    for url in ("/personal", "/questions", "/questions?to=lucy", "/events"):
        html = client.get(url).text
        assert badge(html) == "3", url
        assert "<svg" in html.split('aria-label="질문함')[1].split("</a>")[0]  # Lucide icon inside the link


def test_badge_9_plus_and_exact_nine(client, env, hook, on):
    lara_question(client, hook, 9)
    assert badge(client.get("/personal").text) == "9"
    mcp(client, LUCY, "ask_owner", title="one more")
    assert badge(client.get("/personal").text) == "9+"


def test_badge_disappears_after_answer(client):
    code, q = mcp(client, LUCY, "ask_owner", title="OK?")
    assert badge(client.get("/personal").text) == "1"
    client.post(f"/questions/owner/{q['id']}/answer", data={"answer": "yes"})
    assert badge(client.get("/personal").text) is None


def test_company_view_does_not_count_personal(client):
    t = make(client, lane="personal")
    mcp(client, LUCY, "ask_owner", title="personal one", task_id=t)
    assert badge(client.get("/personal").text) == "1"
    assert badge(client.get("/company").text) is None
    t2 = make(client, lane="company")
    mcp(client, LUCY, "ask_owner", title="company one", task_id=t2)
    assert badge(client.get("/company").text) == "1"
    assert badge(client.get("/personal").text) == "1"


def test_tab_names_order_and_default(client):
    html = client.get("/questions").text
    assert "용진이 답할 질문" not in html
    tabs = re.findall(r'<a href="/questions\?to=(\w+)" class="([^"]*)"[^>]*>.*?</a>', html.split('class="qtabs"')[1].split("</nav>")[0], re.S)
    assert [t[0] for t in tabs] == ["hermes", "muse", "lucy", "kiwi", "owner"]
    assert [t[1] for t in tabs] == ["", "", "", "", "on"]
    nav = html.split('class="qtabs"')[1].split("</nav>")[0]
    assert nav.index("에르메스가 답할 질문") < nav.index("미우(뮤즈)가 답할 질문") < nav.index("루시가 답할 질문") < nav.index("키위가 답할 질문") < nav.index("용용이 답할 질문")
    assert "용용이 답할 질문입니다" in html
    assert "모든 에이전트가 루시에게 남긴" not in html
    lucy = client.get("/questions?to=lucy").text
    assert "모든 에이전트가 루시에게 남긴" in lucy and 'href="/questions?to=lucy" class="on"' in lucy
