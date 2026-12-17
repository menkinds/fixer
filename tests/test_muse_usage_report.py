"""Muse reports its own usage through report_usage; /usage and /flow.json show the last report."""

import pytest

from app import oauth
from tests.test_mcp_dispatch import LUCY, client, env, hook, mcp  # noqa: F401
from tests.test_oauth import get_token


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FIXER_OAUTH_ALLOWED_EMAILS", "owner@example.test")
    oauth.REGISTER_LIMIT.reset()
    oauth.TOKEN_LIMIT.reset()


@pytest.fixture()
def MIU(client):
    return get_token(client, agent="miu", role="muse", lanes=("personal",))[0].json()["access_token"]


def test_muse_reports_own_usage(client, MIU):
    code, out = mcp(client, MIU, "report_usage", percent_used=37.5, reset_at="2026-12-20T09:00+09:00",
                    plan_note="free weekly")
    assert code == 200, out
    assert out["agent"] == "muse" and out["percent_used"] == 37.5 and out["reset_at"]


def test_muse_cannot_report_for_others(client, MIU):
    assert mcp(client, MIU, "report_usage", agent="lucy", percent_used=5)[0] == 403
    assert mcp(client, MIU, "report_usage", percent_used=101)[0] == 400


def test_muse_report_shows_on_usage_page_and_flow(client, MIU):
    mcp(client, MIU, "report_usage", percent_used=12, reset_at="2026-12-20T09:00+09:00")
    mcp(client, MIU, "report_usage", percent_used=44)  # last value wins on the card
    page = client.get("/usage").text
    assert 'data-card="muse"' in page and "44%" in page and "마지막 보고" in page
    muse = [a for a in client.get("/flow.json").json()["agents"] if a["key"] == "muse"]
    if muse:
        assert muse[0]["usage"]["percent"] == 44
