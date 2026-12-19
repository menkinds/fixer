import threading

import pytest

from app import config, scheduler, settings_store
from app.config import load_settings
from tests.test_mcp_dispatch import env, hook  # noqa: F401

KEY = "FIXER_HERMES_TIMEOUT_MIN"  # default "10"


def test_precedence_db_env_default(env, monkeypatch):
    monkeypatch.delenv(KEY, raising=False)
    assert settings_store.get(KEY) == "10" and settings_store.source(KEY) == "default"
    monkeypatch.setenv(KEY, "20")
    assert settings_store.get(KEY) == "20" and settings_store.source(KEY) == "env"
    settings_store.set(KEY, "30")
    assert settings_store.get(KEY) == "30" and settings_store.source(KEY) == "db"
    settings_store.delete(KEY)
    assert settings_store.get(KEY) == "20"


def test_unset_and_empty_strings(env, monkeypatch):
    monkeypatch.delenv("FIXER_HOOK_URL", raising=False)
    assert settings_store.get("FIXER_HOOK_URL") == "" and settings_store.source("FIXER_HOOK_URL") == "unset"
    monkeypatch.setenv(KEY, "")
    assert settings_store.get(KEY) == "10" and settings_store.source(KEY) == "default"
    with pytest.raises(settings_store.SettingsError):
        settings_store.set(KEY, "")


def test_set_refuses_secret_and_unknown_keys(env):
    for key in ("FIXER_HOOK_SECRET", "FIXER_OAUTH_ALLOWED_EMAILS", "FIXER_PORT", "FIXER_DATA_DIR", "NOPE"):
        with pytest.raises(settings_store.SettingsError):
            settings_store.set(key, "x")
        with pytest.raises(settings_store.SettingsError):
            settings_store.delete(key)


def test_set_refuses_invalid_value(env):
    with pytest.raises(settings_store.SettingsError):
        settings_store.set("FIXER_ENABLED", "yes")


def test_db_never_overrides_infra_or_secrets(env, monkeypatch):
    monkeypatch.setenv("FIXER_PORT", "9000")
    conn = settings_store.db.connect()
    conn.execute(settings_store._TABLE)
    conn.execute("INSERT INTO app_settings VALUES ('FIXER_PORT', '1', 'x'), ('FIXER_HOOK_SECRET', 'z', 'x')")
    conn.commit()
    conn.close()
    assert settings_store.get("FIXER_PORT") == "9000"
    assert settings_store.get("FIXER_HOOK_SECRET") != "z"  # the db row is ignored
    assert load_settings().port == 9000


def test_change_seen_on_next_read_and_load_settings(env, monkeypatch):
    monkeypatch.setenv("FIXER_MAX_CONCURRENT", "1")
    assert load_settings().max_concurrent == 1
    settings_store.set("FIXER_MAX_CONCURRENT", "3")
    assert load_settings().max_concurrent == 3
    assert config.validate() == []


def test_scheduler_respects_db_enabled_each_tick(env, monkeypatch):
    monkeypatch.setenv("FIXER_ENABLED", "0")
    monkeypatch.setattr(scheduler, "interval", lambda: 1)
    ticks = []
    monkeypatch.setattr(scheduler, "tick", lambda: ticks.append(1))
    monkeypatch.setattr(scheduler, "_start_workers", lambda: None)
    try:
        scheduler.start(load_settings())
        threading.Event().wait(0.3)
        assert ticks == []
        settings_store.set("FIXER_ENABLED", "1")  # no restart
        for _ in range(40):
            if ticks:
                break
            threading.Event().wait(0.1)
        assert ticks
        settings_store.set("FIXER_ENABLED", "0")
        threading.Event().wait(1.3)
        n = len(ticks)
        threading.Event().wait(1.3)
        assert len(ticks) == n
    finally:
        scheduler.stop()
