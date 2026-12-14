import pytest

from app import debug_fixture


def test_bypass_needs_fixture(monkeypatch):
    monkeypatch.setenv("DEBUG_AUTH_BYPASS", "1")
    monkeypatch.delenv("DEBUG_FIXTURE", raising=False)
    with pytest.raises(RuntimeError):
        debug_fixture.guard()
    monkeypatch.setenv("DEBUG_FIXTURE", "1")
    debug_fixture.guard()


@pytest.mark.parametrize("variant,count", [("empty", 0), ("default", 8), ("long", 120)])
def test_seed(tmp_path, monkeypatch, variant, count):
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DEBUG_FIXTURE", "1")
    assert debug_fixture.seed(variant) == count
    from app import db
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == count


def test_debug_agent_tools():
    from app import agents
    a = agents.BY_NAME["debug"]
    assert a.lanes == ("personal",) and a.mcp_only and a.token_env == "FIXER_DEBUG_TOKEN"
    assert agents.allowed("debug", "create_task") and not agents.allowed("debug", "close_task")
