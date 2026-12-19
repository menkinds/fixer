"""Question chain Hermes -> Muse -> Lucy: escalation, optional Muse webhook, timeout, one send to Lucy."""

from datetime import datetime, timedelta, timezone

import pytest

from app import db, events, lucy_webhook, question_route
from app import oauth
from tests.test_agents import MUSE  # noqa: F401
from tests.test_flow import WH_SECRET, webhook_on, wh  # noqa: F401
from tests.test_hermes import HERMES, FakeHermes, ask, hermes_wh, route_on  # noqa: F401
from tests.test_mcp_dispatch import LARA, LUCY, client, env, hook, make, mcp  # noqa: F401

MUSE_SECRET = "fake-muse-webhook-FFF666"


@pytest.fixture(autouse=True)
def tokens(monkeypatch):
    monkeypatch.setenv("FIXER_HERMES_TOKEN", HERMES)
    monkeypatch.setenv("FIXER_OAUTH_ALLOWED_EMAILS", "owner@example.test")
    oauth.REGISTER_LIMIT.reset()
    oauth.TOKEN_LIMIT.reset()


def muse_on(monkeypatch, public=True):
    if public:
        monkeypatch.setenv("FIXER_PENDING_PUBLIC_AGENTS", "muse")


def muse_hook_on(monkeypatch, fake):
    monkeypatch.setenv("FIXER_MUSE_WEBHOOK_URL", fake.url)
    monkeypatch.setenv("FIXER_MUSE_WEBHOOK_SECRET", MUSE_SECRET)


def level(qid):
    return db.get_question(qid)["route_to"]


def lucy_events(wh, qid):
    return [c for c in wh.calls if c["body"].get("question_id") == qid]


def age(qid, column, minutes):
    old = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    with db.immediate() as conn:
        conn.execute(f"UPDATE questions SET {column} = ? WHERE id = ?", (old, qid))


@pytest.fixture
def fake_muse():
    h = FakeHermes()
    yield h
    h.close()


def test_hermes_to_muse_to_lucy(client, wh, hermes_wh, monkeypatch, MUSE):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    _, q = ask(client, LARA)
    assert level(q["id"]) == "hermes" and wh.calls == []
    code, out = mcp(client, HERMES, "escalate_to_muse", id=q["id"], note="PR 상태 확인이 필요해요")
    assert code == 200 and out["route_to"] == "muse" and "PR 상태" in out["body"]
    assert db.get_question(q["id"])["muse_sent_at"] and wh.calls == []  # not with Lucy yet
    code, out = mcp(client, MUSE, "escalate_to_lucy", id=q["id"], note="머지 판단이라 올림")
    assert code == 200 and out["route_to"] == "lucy"
    assert len(lucy_events(wh, q["id"])) == 1 and wh.calls[0]["body"]["event"] == "question_asked"
    page = client.get("/events").text
    assert "뮤즈에게 올림" in page and "루시에게 올림" in page and "머지 판단이라 올림" in page
    assert mcp(client, LUCY, "answer_question", id=q["id"], action="close", answer="ok")[0] == 200  # Lucy answers any


def test_muse_answers_without_escalation(client, wh, hermes_wh, monkeypatch, MUSE):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    _, q = ask(client, LARA)
    mcp(client, HERMES, "escalate_to_muse", id=q["id"], note="모르겠어요")
    code, out = mcp(client, MUSE, "answer_question", id=q["id"], action="close", answer="뮤즈 답")
    assert code == 200 and out["question"]["status"] == "answered"
    assert wh.calls == []
    assert question_route.muse_fallback_pass(datetime.now(timezone.utc) + timedelta(hours=5)) == 0
    assert wh.calls == []


def test_notes_are_required_for_new_escalations(client, hermes_wh, monkeypatch, MUSE):
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    _, q = ask(client, LARA)
    assert mcp(client, HERMES, "escalate_to_muse", id=q["id"])[0] == 400
    mcp(client, HERMES, "escalate_to_muse", id=q["id"], note="x")
    assert mcp(client, MUSE, "escalate_to_lucy", id=q["id"])[0] == 400
    assert level(q["id"]) == "muse"


def test_only_right_roles_escalate(client, hermes_wh, monkeypatch, MUSE):
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    _, q = ask(client, LARA)
    assert mcp(client, MUSE, "escalate_to_muse", id=q["id"], note="x")[0] == 403
    for tok in (LUCY, LARA):
        assert mcp(client, tok, "escalate_to_muse", id=q["id"], note="x")[0] == 403
    assert level(q["id"]) == "hermes"


def test_timeout_moves_muse_question_to_lucy(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    _, q = ask(client, LARA)
    mcp(client, HERMES, "escalate_to_muse", id=q["id"], note="x")
    now = datetime.now(timezone.utc)
    assert question_route.muse_fallback_pass(now + timedelta(minutes=29)) == 0  # default 30
    assert level(q["id"]) == "muse"
    assert question_route.muse_fallback_pass(now + timedelta(minutes=31)) == 1
    assert level(q["id"]) == "lucy" and len(lucy_events(wh, q["id"])) == 1
    assert question_route.muse_fallback_pass(now + timedelta(minutes=60)) == 0  # one winner
    assert len(lucy_events(wh, q["id"])) == 1
    page = client.get("/events").text
    assert "tachikoma" in page and "timeout" in page


def test_timeout_minutes_setting(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    monkeypatch.setenv("FIXER_MUSE_ANSWER_TIMEOUT_MIN", "5")
    _, q = ask(client, LARA)
    mcp(client, HERMES, "escalate_to_muse", id=q["id"], note="x")
    age(q["id"], "muse_sent_at", 6)
    assert question_route.muse_fallback_pass() == 1 and level(q["id"]) == "lucy"


def test_timeout_minutes_old_name_fallback(monkeypatch):
    monkeypatch.delenv("FIXER_MUSE_ANSWER_TIMEOUT_MIN", raising=False)
    monkeypatch.setenv("MUSE_ANSWER_TIMEOUT_MIN", "7")
    assert question_route.muse_timeout_min() == 7
    monkeypatch.setenv("FIXER_MUSE_ANSWER_TIMEOUT_MIN", "3")
    assert question_route.muse_timeout_min() == 3


def test_webhook_failure_goes_to_lucy(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    bad = FakeHermes(status=500)
    try:
        muse_hook_on(monkeypatch, bad)
        _, q = ask(client, LARA)
        code, out = mcp(client, HERMES, "escalate_to_muse", id=q["id"], note="x")
        assert code == 200 and out["route_to"] == "lucy"
        assert len(bad.calls) == question_route.MUSE_TRIES
        assert len(lucy_events(wh, q["id"])) == 1
    finally:
        bad.close()


def test_webhook_success_sends_once_with_secret(client, wh, hermes_wh, fake_muse, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    muse_hook_on(monkeypatch, fake_muse)
    _, q = ask(client, LARA)
    mcp(client, HERMES, "escalate_to_muse", id=q["id"], note="x")
    assert level(q["id"]) == "muse" and len(fake_muse.calls) == 1
    c = fake_muse.calls[0]
    assert c["headers"]["Authorization"] == f"Bearer {MUSE_SECRET}"
    assert c["body"]["event"] == "question_asked" and c["body"]["question_id"] == q["id"]
    assert mcp(client, HERMES, "escalate_to_muse", id=q["id"], note="x")[0] == 409
    assert len(fake_muse.calls) == 1 and wh.calls == []


def test_hermes_timeout_goes_to_muse_first_when_set_up(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    _, q = ask(client, LARA)
    age(q["id"], "hermes_sent_at", 11)
    assert question_route.fallback_pass() == 1
    assert level(q["id"]) == "muse" and wh.calls == []
    age(q["id"], "muse_sent_at", 31)
    assert question_route.muse_fallback_pass() == 1
    assert level(q["id"]) == "lucy" and len(lucy_events(wh, q["id"])) == 1


def test_muse_set_up_by_pending_keys_or_webhook(monkeypatch):
    for k in ("FIXER_PENDING_KEYS", "FIXER_PENDING_PUBLIC_AGENTS", "FIXER_MUSE_WEBHOOK_URL"):
        monkeypatch.delenv(k, raising=False)
    assert not question_route.muse_set_up()
    monkeypatch.setenv("FIXER_PENDING_KEYS", "lucy:abc")
    assert not question_route.muse_set_up()
    monkeypatch.setenv("FIXER_PENDING_KEYS", "lucy:abc,muse:def")
    assert question_route.muse_set_up()
    monkeypatch.delenv("FIXER_PENDING_KEYS")
    monkeypatch.setenv("FIXER_MUSE_WEBHOOK_URL", "http://127.0.0.1:9/x")
    assert question_route.muse_set_up()


def test_muse_not_set_up_goes_straight_to_lucy(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    monkeypatch.delenv("FIXER_PENDING_KEYS", raising=False)
    monkeypatch.delenv("FIXER_PENDING_PUBLIC_AGENTS", raising=False)
    _, q = ask(client, LARA)
    age(q["id"], "hermes_sent_at", 11)
    assert question_route.fallback_pass() == 1
    assert level(q["id"]) == "lucy" and len(lucy_events(wh, q["id"])) == 1
    _, q2 = ask(client, LARA, title="두번째")
    code, out = mcp(client, HERMES, "escalate_to_muse", id=q2["id"], note="x")
    assert code == 200 and out["route_to"] == "lucy"  # no Muse: straight to Lucy
    assert db.get_question(q2["id"])["muse_sent_at"] is None


def test_no_double_send_to_lucy(client, wh, hermes_wh, monkeypatch, MUSE):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    _, q = ask(client, LARA)
    mcp(client, HERMES, "escalate_to_muse", id=q["id"], note="x")
    age(q["id"], "muse_sent_at", 31)
    assert mcp(client, MUSE, "escalate_to_lucy", id=q["id"], note="자 올립니다")[0] == 200
    assert question_route.muse_fallback_pass() == 0  # timeout lost the race
    assert mcp(client, MUSE, "escalate_to_lucy", id=q["id"], note="again")[0] == 409
    assert db.hand_to_lucy(q["id"], None, ("hermes", "muse")) is None
    assert len(lucy_events(wh, q["id"])) == 1
    # even a second direct send is blocked by the event id
    assert lucy_webhook.notify_question_asked(db.get_question(q["id"])) is False
    assert len(lucy_events(wh, q["id"])) == 1


def test_llm_hand_off_goes_to_muse_when_set_up(client, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    muse_on(monkeypatch)
    _, q = ask(client, LARA)
    wh.calls.clear()  # the ask itself went to Lucy (default route)
    db.mark_sent_to_hermes(q["id"])
    question_route.move_up(q["id"], "무료 LLM: 판단 필요", "llm", "x")
    assert level(q["id"]) == "muse" and wh.calls == []


def test_agent_pending_counts_muse_level(client, hermes_wh, monkeypatch):
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    _, q = ask(client, LARA)
    assert client.get("/agent-pending?agent=muse").json()["open"] == 0
    mcp(client, HERMES, "escalate_to_muse", id=q["id"], note="x")
    r = client.get("/agent-pending?agent=muse")
    assert r.status_code == 200 and r.json()["open"] == 1 and len(r.json()["latest_id_hash"]) == 8


def test_inbox_shows_levels_with_filter(client, hermes_wh, monkeypatch):
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    _, a = ask(client, LARA, title="루시단계질문")
    db.hand_to_lucy(a["id"])
    _, b = ask(client, LARA, title="뮤즈단계질문")
    mcp(client, HERMES, "escalate_to_muse", id=b["id"], note="x")
    _, c = ask(client, LARA, title="에르메스단계질문")
    page = client.get("/questions?to=lucy").text
    assert "루시단계질문" in page and "뮤즈단계질문" not in page and "에르메스단계질문" not in page
    page = client.get("/questions?to=lucy&level=muse").text
    assert "뮤즈단계질문" in page and "루시단계질문" not in page and "뮤즈 단계" in page
    assert "에르메스단계질문" in client.get("/questions?to=lucy&level=hermes").text
    allp = client.get("/questions?to=lucy&level=all").text
    assert all(t in allp for t in ("루시단계질문", "뮤즈단계질문", "에르메스단계질문"))


def test_miu_inbox_tab_lists_only_muse_level(client, wh, hermes_wh, monkeypatch):
    """The 미우 tab of 질문함 shows open questions at the Muse level, and its count matches the list."""
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    _, q1 = ask(client, LARA)
    _, q2 = ask(client, LARA)
    html = client.get("/questions?to=muse").text
    assert "미우에게 열린 질문 없음" in html and 'aria-label="미우(뮤즈)가 답할 질문 (0)"' in html
    mcp(client, HERMES, "escalate_to_muse", id=q1["id"], note="미우가 볼 질문")
    html = client.get("/questions?to=muse").text
    assert 'aria-label="미우(뮤즈)가 답할 질문 (1)"' in html and html.count('<div class="card">') == 1
    assert "미우가 볼 질문" in html
    lucy = client.get("/questions?to=lucy").text
    assert "미우가 볼 질문" not in lucy and lucy.count('<div class="card">') == 0  # q2 is at the Hermes level, not Lucy


def test_hermes_escalate_to_lucy_goes_to_muse_when_set_up(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    _, q = ask(client, LARA)
    code, out = mcp(client, HERMES, "escalate_to_lucy", id=q["id"], note="머지 관련")
    assert code == 200 and out["route_to"] == "muse" and "Muse" in out["message"]
    row = db.get_question(q["id"])
    assert row["muse_sent_at"] and row["route_to"] == "muse"
    assert wh.calls == []  # the Lucy webhook did not fire
    assert "머지 관련" in out["body"]


def test_hermes_escalate_to_lucy_goes_to_lucy_without_muse(client, wh, hermes_wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    monkeypatch.delenv("FIXER_PENDING_KEYS", raising=False)
    monkeypatch.delenv("FIXER_PENDING_PUBLIC_AGENTS", raising=False)
    _, q = ask(client, LARA)
    code, out = mcp(client, HERMES, "escalate_to_lucy", id=q["id"], note="x")
    assert code == 200 and out["route_to"] == "lucy"
    assert db.get_question(q["id"])["muse_sent_at"] is None
    assert len(lucy_events(wh, q["id"])) == 1


def test_muse_escalate_to_lucy_still_goes_to_lucy(client, wh, hermes_wh, monkeypatch, MUSE):
    webhook_on(monkeypatch, wh)
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    _, q = ask(client, LARA)
    mcp(client, HERMES, "escalate_to_muse", id=q["id"], note="x")
    code, out = mcp(client, MUSE, "escalate_to_lucy", id=q["id"], note="y")
    assert code == 200 and out["route_to"] == "lucy" and len(lucy_events(wh, q["id"])) == 1


def test_hermes_escalate_to_lucy_empty_note_rejected_with_muse(client, wh, hermes_wh, monkeypatch):
    route_on(monkeypatch, hermes_wh)
    muse_on(monkeypatch)
    _, q = ask(client, LARA)
    for kw in ({}, {"note": "   "}):
        assert mcp(client, HERMES, "escalate_to_lucy", id=q["id"], **kw)[0] == 400
    assert level(q["id"]) == "hermes"
