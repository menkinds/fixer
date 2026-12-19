"""/settings: owner only, non-secret settings, source, validation, reset, no secret values in HTML."""

import hashlib

import pytest

from app import config, settings_store
from tests.test_mcp_dispatch import client, env, hook  # noqa: F401

OWNER = {"Cf-Access-Authenticated-User-Email": "owner@example.test"}
KEY = "FIXER_HERMES_TIMEOUT_MIN"  # default 10, range 1..120


@pytest.fixture(autouse=True)
def owner(monkeypatch):
    monkeypatch.setenv("FIXER_OAUTH_ALLOWED_EMAILS", "owner@example.test")
    monkeypatch.delenv(KEY, raising=False)


def test_page_loads_for_owner(client):
    r = client.get("/settings", headers=OWNER)
    assert r.status_code == 200
    assert f'name="{KEY}"' in r.text and 'href="/settings"' in r.text
    for k in ("FIXER_PORT", "FIXER_BIND_HOST", "FIXER_DATA_DIR", "FIXER_OAUTH_ALLOWED_EMAILS", "FIXER_LUCY_TOKEN"):
        assert f'name="{k}"' not in r.text


def test_unauthorized_refused(client):
    other = {"Cf-Access-Authenticated-User-Email": "x@example.test"}
    assert client.get("/settings").status_code == 403
    assert client.get("/settings", headers=other).status_code == 403
    assert client.post("/settings", data={KEY: "20"}).status_code == 403
    assert client.post("/settings", data={KEY: "20"}, headers=other).status_code == 403
    assert settings_store.source(KEY) == "default"


def test_cross_site_post_refused(client):
    r = client.post("/settings", data={KEY: "20"}, headers={**OWNER, "Origin": "https://evil.test"})
    assert r.status_code == 403 and settings_store.source(KEY) == "default"


def test_valid_save_changes_effective_value(client):
    r = client.post("/settings", data={KEY: "20"}, headers=OWNER, follow_redirects=False)
    assert r.status_code == 303
    assert settings_store.get(KEY) == "20" and settings_store.source(KEY) == "db"
    assert 'data-source="db"' in client.get("/settings", headers=OWNER).text


def test_invalid_value_rejected_with_field_error(client):
    r = client.post("/settings", data={KEY: "9999", "FIXER_ATTACHMENT_MAX_COUNT": "abc"}, headers=OWNER)
    assert r.status_code == 400
    assert f'data-error="{KEY}"' in r.text and 'data-error="FIXER_ATTACHMENT_MAX_COUNT"' in r.text
    assert settings_store.source(KEY) == "default"
    assert settings_store.source("FIXER_ATTACHMENT_MAX_COUNT") != "db"


def test_reset_removes_db_row(client):
    settings_store.set(KEY, "30")
    r = client.post("/settings", data={"reset": KEY}, headers=OWNER, follow_redirects=False)
    assert r.status_code == 303 and settings_store.source(KEY) == "default"
    assert client.post("/settings", data={"reset": "FIXER_PORT"}, headers=OWNER).status_code == 400


def test_secret_and_infra_keys_cannot_be_saved(client):
    client.post("/settings", data={"FIXER_PORT": "1", "FIXER_LUCY_TOKEN": "x", "FIXER_OAUTH_ALLOWED_EMAILS": "a@b.c"}, headers=OWNER)
    with pytest.raises(settings_store.SettingsError):
        settings_store.set("FIXER_LUCY_TOKEN", "x")
    assert settings_store._db_value("FIXER_LUCY_TOKEN") == "" and settings_store._db_value("FIXER_PORT") == ""


def test_secret_values_never_in_html(client, monkeypatch):
    for i, k in enumerate(config.SECRET_KEYS):
        if k != "FIXER_OAUTH_ALLOWED_EMAILS":
            monkeypatch.setenv(k, f"zz-secret-value-{i}-qq")
    html = client.get("/settings", headers=OWNER).text
    assert "zz-secret-value" not in html
    assert all(k in html for k in config.SECRET_KEYS)
    h = hashlib.sha256(b"zz-secret-value-0-qq").hexdigest()
    assert h[:4] in html and h[:12] not in html
