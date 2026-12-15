import pytest

from app import agents, eyes_fixture


def test_bypass_needs_fixture(monkeypatch):
    monkeypatch.setenv("EYES_AUTH_BYPASS", "1")
    monkeypatch.delenv("EYES_FIXTURE", raising=False)
    with pytest.raises(RuntimeError):
        eyes_fixture.guard()
    monkeypatch.setenv("EYES_FIXTURE", "1")
    eyes_fixture.guard()


@pytest.mark.parametrize("variant,count", [("empty", 0), ("default", 8), ("long", 120)])
def test_seed(tmp_path, monkeypatch, variant, count):
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("EYES_FIXTURE", "1")
    assert eyes_fixture.seed(variant) == count
    from app import db
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == count


def test_debug_agent_tools():
    from app import agents
    a = agents.BY_NAME["eyes"]
    assert a.lanes == ("personal",) and a.mcp_only and a.token_env == "FIXER_EYES_TOKEN"
    assert agents.allowed("eyes", "create_task") and not agents.allowed("eyes", "close_task")


def test_old_debug_token_key_still_works(monkeypatch):
    from app import auth
    monkeypatch.delenv("FIXER_EYES_TOKEN", raising=False)
    monkeypatch.setenv("FIXER_DEBUG_TOKEN", "old-tok")
    assert auth._identify("Bearer old-tok") == (agents.BY_NAME["eyes"].lanes, "eyes")
    monkeypatch.setenv("FIXER_EYES_TOKEN", "new-tok")
    assert auth._identify("Bearer new-tok")[1] == "eyes" and auth._identify("Bearer old-tok") is None
