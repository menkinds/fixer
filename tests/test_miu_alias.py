"""GBrain token "miu" is the leadership agent 미우 (muse): one agent on the home map, one avatar row."""
import re

from app import flow, flowsvg, ui
from tests.test_mcp_dispatch import client, env, hook  # noqa: F401

LISTED = [
    {"name": "miu", "profile_summary": "meta", "last_used": "2026-12-14T01:00:00+00:00", "group": ""},
    {"name": "Muse", "profile_summary": "", "last_used": "2026-12-14T02:00:00+00:00", "group": "company"},
    {"name": "Hermes", "profile_summary": "", "last_used": "", "group": ""},
    {"name": "lara", "profile_summary": "", "last_used": "", "group": ""},
]


def test_canon():
    for n in ("miu", "MIU", "미우", "muse", "뮤즈"):
        assert flow.canon(n) == "muse"
    for n in ("hermes", "에르메스", "헤르메스"):
        assert flow.canon(n) == "hermes"


def test_one_miu(client, env, monkeypatch):
    monkeypatch.setattr(flow, "_gbrain_list", lambda: (list(LISTED), False))
    st = flow.state()
    keys = [a["key"] for a in st["agents"]]
    assert keys.count("muse") == 1 and "hermes" in keys
    muse = next(a for a in st["agents"] if a["key"] == "muse")
    assert muse["last_used"] == "2026-12-14T02:00:00+00:00"  # newest contact wins
    personal, company = flowsvg.agent_groups(st)
    for items in (personal, company):
        idents = [i for i, _l, _r in items]
        assert "miu" not in idents and "muse" not in idents and "hermes" not in idents
        assert not [l for _i, l, _r in items if l.casefold() in ("miu", "muse", "hermes")]
    assert not [s for s in flowsvg.stub_cards(st) if s[0] in ("miu", "muse", "hermes")]
    html = client.get("/").text
    assert len(re.findall(r'data-node="miu"', html)) >= 1
    assert 'data-agent="muse"' in html
    rows = [r for r in ui.avatar_rows() if r["label"] == "미우"]
    assert len(rows) == 1 and rows[0]["id"] == "muse"
    assert not [r for r in ui.avatar_rows() if r["id"] == "miu"]
