"""Lucy weekly usage parsed from 문서함 events (report_event) into the agent_usage samples."""
import pytest

from app import db, events, usage
from tests.test_mcp_dispatch import LUCY, client, env, hook, mcp  # noqa: F401


@pytest.mark.parametrize("note,want", [
    ("정리 끝. 주간 사용량 41%", 41.0),
    ("정리 끝. 주간 사용량 41.5%", 41.5),
    ("정리 끝 · 주간 사용량 7.25 %", 7.25),
    ("FIXER 처리 후 주간 사용량 63%", 63.0),
    ("주간 사용량 없음", None),
    ("사용량 41%", None),
    ("주간 사용량 101%", None),
    (None, None),
])
def test_parse(note, want):
    assert events.parse_weekly_usage(note) == want


def _rows():
    c = db.connect()
    try:
        return [dict(r) for r in c.execute("SELECT * FROM agent_usage ORDER BY id")]
    finally:
        c.close()


def test_report_event_stores_sample_once(client, env):
    code, ev = mcp(client, LUCY, "report_event", kind="other", result="info", note="끝 · 주간 사용량 41.5%")
    assert code == 200
    rows = _rows()
    assert len(rows) == 1 and rows[0]["agent"] == "lucy" and rows[0]["percent_used"] == 41.5
    assert rows[0]["event_id"] == ev["id"] and rows[0]["recorded_at"] == ev["created_at"]
    assert events.usage_from_event(ev) is False  # same event again
    assert len(_rows()) == 1
    assert len(usage.lucy_series(7)) == 1
    mcp(client, LUCY, "report_event", kind="other", result="info", note="사용량 얘기 없음")
    assert len(_rows()) == 1


def test_report_usage_still_works_next_to_event_sample(client, env):
    mcp(client, LUCY, "report_event", kind="other", result="info", note="주간 사용량 10%")
    code, _ = mcp(client, LUCY, "report_usage", agent="lucy", percent_used=10)
    assert code == 200 and len(_rows()) == 2


def test_backfill_idempotent(client, env):
    for note in ("a 주간 사용량 20%", "b 주간 사용량 30.5%", "c 없음", "d 주간 사용량 150%"):
        events.record("other", "info", actor="lucy", note=note)
    events.record("other", "info", actor="hermes", note="주간 사용량 99%")
    assert _rows() == []
    db.init_db()
    assert [r["percent_used"] for r in _rows()] == [20.0, 30.5]
    db.init_db()
    assert len(_rows()) == 2
