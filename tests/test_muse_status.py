"""Miu status card on /hermes, the badge on the 미우 tab, and the non-blocking Hermes fetch."""

import time
from datetime import datetime, timedelta, timezone

import pytest

from app import db, events, hermes_status, muse_status, question_route
from tests.test_mcp_dispatch import client, env, hook  # noqa: F401

NOW = datetime.now(timezone.utc)


def ago(**kw) -> str:
    return (NOW - timedelta(**kw)).isoformat(timespec="seconds")


@pytest.fixture
def muse_on(monkeypatch):
    monkeypatch.setenv("FIXER_PENDING_PUBLIC_AGENTS", "muse")


@pytest.fixture
def muse_off(monkeypatch):
    monkeypatch.delenv("FIXER_PENDING_PUBLIC_AGENTS", raising=False)
    monkeypatch.delenv("FIXER_MUSE_WEBHOOK_URL", raising=False)


def put_question(qid, status="open", route="muse", sent=None, answered=None, created=None):
    with db.immediate() as conn:
        conn.execute("INSERT INTO questions (id, text, created_at, status, route_to, muse_sent_at, answered_at)"
                     " VALUES (?, 'q', ?, ?, ?, ?, ?)", (qid, created or ago(hours=30), status, route, sent, answered))


def put_event(note, at):
    events.record("other", "info", actor="tachikoma", note=note, notify=False)
    with db.immediate() as conn:
        conn.execute("UPDATE events SET created_at = ? WHERE id = (SELECT MAX(id) FROM events)", (at,))


# ---- acceptance 2: state function
@pytest.mark.parametrize("set_up,open_n,wait,age_h,label", [
    (False, 0, None, None, "경고"),
    (True, 0, None, None, "정상"),
    (True, 1, 10, 1, "정상"),
    (True, 1, 31, 1, "주의"),
    (True, 1, 60, 1, "주의"),
    (True, 1, 61, 1, "경고"),
    (True, 1, 5, 25, "경고"),
    (True, 1, 5, None, "경고"),
    (True, 0, None, 30, "정상"),
])
def test_state_table(set_up, open_n, wait, age_h, label):
    s = muse_status.compute_state(set_up, open_n, wait, age_h, 30)
    assert s["label"] == label
    assert bool(s["reason"]) == (label != "정상")
    assert s["icon"] == {"정상": "check", "주의": "clock", "경고": "triangle-alert"}[label]


# ---- acceptance 3: 24h counts
def test_counts_ignore_old_rows_and_other_levels(client, muse_on):
    put_question("a", "answered", "muse", answered=ago(hours=2))
    put_question("b", "answered", "muse", answered=ago(hours=30))
    put_question("c", "answered", "hermes", answered=ago(hours=2))
    put_question("d", "answered", "lucy", answered=ago(hours=2))
    note = question_route.MUSE_TIMEOUT_NOTE.format(minutes=30)
    put_event(f"{note}: 루시에게 올림 - x", ago(hours=1))
    put_event(f"{note}: 루시에게 올림 - old", ago(hours=25))
    put_event("뮤즈 웹훅 실패: 루시에게 올림 - x", ago(hours=1))
    v = muse_status.view(NOW)
    assert v["answered_24h"] == 1
    assert v["timed_out_24h"] == 1


def test_open_question_age_and_page(client, muse_on, monkeypatch):
    monkeypatch.setenv("FIXER_MUSE_ANSWER_TIMEOUT_MIN", "30")
    db.touch_agent("muse")
    put_question("o1", sent=ago(minutes=31))
    v = muse_status.view(NOW)
    assert v["open"] == 1 and v["oldest_wait_min"] == 31
    html = client.get("/hermes").text
    assert 'data-muse-state="warn"' in html and "주의" in html
    assert "설정됨" in html and "제한 시간 30분" in html


def test_page_empty_and_not_set_up(client, muse_off):
    html = client.get("/hermes").text
    assert 'data-muse-state="alert"' in html and "알림 경로가 없어 미우가 질문을 모릅니다." in html
    assert "설정 안 됨" in html and "기록 없음" in html


def test_page_normal_empty(client, muse_on):
    html = client.get("/hermes").text
    assert 'data-muse-state="ok"' in html and "미우에게 열린 질문 없음" in html


def test_db_error_does_not_break_page(client, muse_on, monkeypatch):
    monkeypatch.setattr(muse_status, "_counts", lambda now: (_ for _ in ()).throw(RuntimeError("x")))
    r = client.get("/hermes")
    assert r.status_code == 200 and "읽지 못했습니다" in r.text


# ---- acceptance 4: no secrets
def test_no_secret_values(client, muse_on, monkeypatch):
    fake = {"FIXER_MUSE_WEBHOOK_SECRET": "fake-muse-secret-ZZZ111", "FIXER_MUSE_WEBHOOK_URL": "http://muse.invalid/fake-path-QQQ",
            "FIXER_HERMES_API_KEY": "fake-hermes-key-YYY222", "FIXER_LUCY_TOKEN": "fake-lucy-token-XXX333"}
    for k, v in fake.items():
        monkeypatch.setenv(k, v)
    html = client.get("/hermes").text
    for v in fake.values():
        assert v not in html
    assert "fake-path-QQQ" not in html and "설정됨" in html


# ---- acceptance 5: tab badge
def test_badge_only_on_muse_tab(client, muse_off):
    assert "data-muse-badge" in client.get("/questions?to=muse").text
    assert 'href="/hermes"' in client.get("/questions?to=muse").text.split("data-muse-badge", 1)[1]
    for to in ("lucy", "owner", "hermes"):
        assert "data-muse-badge" not in client.get(f"/questions?to={to}").text


# ---- acceptance 1: deadline
def test_hermes_down_page_is_fast(client, monkeypatch):
    def slow(path, key="", base=""):
        time.sleep(1.5)
        return 200, {"status": "ok"}

    monkeypatch.setattr(hermes_status, "_get", slow)
    monkeypatch.setattr(hermes_status, "DEADLINE", 0.2)
    monkeypatch.setenv("FIXER_HERMES_API_KEY", "fake-key")
    client.get("/usage")  # warm up app and database so only the Hermes wait is timed
    t = time.monotonic()
    r = client.get("/hermes")
    assert time.monotonic() - t < 1.2  # the fake request sleeps 1.5 s: the deadline, not the request, ended the wait
    assert 'data-hermes-state="down"' in r.text


def test_sessions_slow_gives_error_state(monkeypatch):
    def get(path, key="", base=""):
        if path == "/health":
            return 200, {"status": "ok", "version": "1"}
        time.sleep(1.5)
        return 200, {"sessions": []}

    monkeypatch.setattr(hermes_status, "_get", get)
    monkeypatch.setattr(hermes_status, "DEADLINE", 0.2)
    monkeypatch.setenv("FIXER_HERMES_API_KEY", "fake-key")
    res = hermes_status.fetch()
    assert res["state"] == "up" and res["sessions_state"] == "error"
