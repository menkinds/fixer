import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import cli, db, gtasks_import, tachikoma
from app.app import create_app
from tests.test_mcp_dispatch import COMPANY_SECRET, HOOK_SECRET, LARA, LUCY, MOTOKO, FakeHook, hook  # noqa: F401

FIX = Path(__file__).parent / "fixtures"
CANON = FIX / "gtasks_canonical.json"
HALO = FIX / "gtasks_api_halo.json"


def load(p):
    return json.loads(p.read_text())


@pytest.fixture
def env(tmp_path, monkeypatch, hook):  # noqa: F811
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path / "d"))
    monkeypatch.setenv("FIXER_LUCY_TOKEN", LUCY)
    monkeypatch.setenv("FIXER_LARA_TOKEN", LARA)
    monkeypatch.setenv("FIXER_MOTOKO_TOKEN", MOTOKO)
    monkeypatch.setenv("FIXER_HOOK_URL", hook.url)
    monkeypatch.setenv("FIXER_HOOK_SECRET", HOOK_SECRET)
    monkeypatch.setenv("FIXER_DISPATCH", "0")
    return tmp_path / "d"


@pytest.fixture
def client(env):
    return TestClient(create_app())


def H(t):
    return {"Authorization": f"Bearer {t}"}


def count(env):
    db.init_db()
    return sqlite3.connect(env / "fixer.db").execute("SELECT COUNT(*) FROM tasks").fetchone()[0]


def by_key(lane):
    return {t["source_key"]: t for t in db.list_tasks(lane)}


def test_personal_import_and_api(client):
    rep = gtasks_import.build_report(load(CANON))
    assert rep["totals"] == {"source": 7, "imported": 3, "already": 0, "skipped": 4}
    p = by_key("personal")
    assert set(p) == {"gtasks:t-open", "gtasks:t-done", "gtasks:t-child"}
    o, d = p["gtasks:t-open"], p["gtasks:t-done"]
    assert (o["status"], o["triage"], o["lane"], o["body"]) == ("new", None, "personal", "Fake notes")
    assert o["due"] == "2026-03-01T00:00:00.000Z" and o["created_at"] == "2026-02-01T10:00:00+00:00"
    assert (d["status"], d["triage"], d["body"], d["due"]) == ("archived", None, None, None)
    api = client.get("/api/tasks?lane=personal", headers=H(LUCY)).json()
    assert {t["source_key"] for t in api} == set(p)
    assert db.list_tasks("company") == []
    assert [x["title"] for x in rep["missing_notes"]] == ["Fake done task"]
    assert rep["skipped_unknown_list"] == [{"list": "Something Else", "tasks": 2}]
    assert {s["reason"] for s in rep["skipped_tasks"]} == {"deleted", "missing id or title"}
    assert rep["parent_tasks"] == [{"list": "MenKinds/Fixer", "title": "Fake child task"}]
    assert "Fake other" not in [t["title"] for t in db.list_tasks("personal")]


@pytest.mark.parametrize("name", ["HALO", "halo", " Halo "])
def test_halo_company_only(client, name):
    data = load(HALO)
    data["items"][0]["title"] = name
    gtasks_import.build_report(data)
    assert {t["title"] for t in db.list_tasks("company")} == {"Fake halo task", "Fake halo open"}
    assert client.get("/api/tasks?lane=personal", headers=H(LUCY)).json() == []
    assert len(client.get("/api/tasks?lane=company", headers=H(LUCY)).json()) == 2


def test_idempotent_and_no_overwrite(env):
    gtasks_import.build_report(load(CANON))
    n = count(env)
    tid = by_key("personal")["gtasks:t-open"]["id"]
    db.update_task(tid, {"title": "Edited by operator"})
    rep = gtasks_import.build_report(load(CANON))
    assert count(env) == n
    assert rep["totals"]["imported"] == 0 and rep["totals"]["already"] == 3
    assert db.get_task(tid)["title"] == "Edited by operator"
    assert rep["title_differs"] == [{"list": "MenKinds/Fixer", "source_title": "Fake open task",
                                     "fixer_title": "Edited by operator"}]


def test_same_title_without_key_is_not_match(env):
    db.create_task("personal", "Fake open task")
    rep = gtasks_import.build_report(load(CANON))
    assert count(env) == 4
    assert rep["title_collisions"] == [{"list": "MenKinds/Fixer", "title": "Fake open task"}]


def test_dry_run_writes_nothing(env):
    rep = gtasks_import.build_report(load(CANON), dry_run=True)
    assert rep["totals"]["imported"] == 3 and count(env) == 0


def test_raw_array_and_bad_shape(env):
    gtasks_import.build_report(load(HALO)["items"])
    assert count(env) == 2
    with pytest.raises(gtasks_import.SnapshotError):
        gtasks_import.build_report({"nope": 1})


def test_api_permissions(client, env):
    assert client.post("/api/import", json=load(CANON), headers=H(LARA)).status_code == 403
    assert client.post("/api/import", json=load(HALO), headers=H(LARA)).status_code == 403
    assert client.post("/api/import", json=load(CANON), headers=H(MOTOKO)).status_code == 403
    assert client.post("/api/import", json=load(CANON)).status_code == 401
    assert count(env) == 0
    r = client.post("/api/import", json={"dry_run": True, "data": load(CANON)}, headers=H(LUCY))
    assert r.status_code == 200 and r.json()["dry_run"] is True and count(env) == 0
    r = client.post("/api/import", json=load(CANON), headers=H(LUCY))
    assert r.status_code == 200 and r.json()["totals"]["imported"] == 3 and count(env) == 3
    assert client.post("/api/import", json={"x": 1}, headers=H(LUCY)).status_code == 400


def test_no_dispatch(client, env, hook, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    kicks = []
    real_kick = tachikoma.kick
    monkeypatch.setattr(tachikoma, "kick", lambda *a, **k: kicks.append(1))
    assert client.post("/api/import", json=load(CANON), headers=H(LUCY)).status_code == 200
    assert kicks == []
    assert not any(db.is_eligible(t) for t in db.list_tasks("personal"))
    monkeypatch.setattr(tachikoma, "kick", real_kick)
    tachikoma.run_pass()
    assert hook.calls == []
    assert {t["status"] for t in db.list_tasks("personal")} == {"new", "archived"}


def test_cli(env, tmp_path, capsys):
    assert cli.main(["import", "--dry-run", str(CANON)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["totals"]["imported"] == 3 and count(env) == 0
    rp = tmp_path / "r.json"
    assert cli.main(["import", "--report", str(rp), str(CANON)]) == 0
    capsys.readouterr()
    assert count(env) == 3 and json.loads(rp.read_text())["totals"]["imported"] == 3
    assert cli.main(["import", str(tmp_path / "missing.json")]) == 1
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert cli.main(["import", str(bad)]) == 1
    assert cli.main(["import"]) == 2
    assert cli.main(["import", "--bogus", str(CANON)]) == 2
    assert cli.main(["import", "--report"]) == 2


def test_ui_archive_section(client):
    gtasks_import.build_report(load(CANON))
    html = client.get("/personal").text
    assert "보관 (1)" in html
    sec = html.split("보관 (1)")[1]
    assert "Fake done task" in sec.split("</details>")[0] and "기타" not in html


def test_old_db_gets_due(tmp_path, monkeypatch):
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path))
    c = sqlite3.connect(tmp_path / "fixer.db")
    c.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, lane TEXT NOT NULL, title TEXT NOT NULL, body TEXT,"
              " status TEXT NOT NULL DEFAULT 'new', triage TEXT, source_key TEXT, created_at TEXT NOT NULL,"
              " updated_at TEXT NOT NULL)")
    c.commit(); c.close()
    db.init_db()
    assert "due" in {r[1] for r in sqlite3.connect(tmp_path / "fixer.db").execute("PRAGMA table_info(tasks)")}


def test_lane_sections_collapsible_and_save_in_header(client):
    html = client.get("/personal").text
    assert '<details class="sec" id="sec-inbox" open>' in html
    assert 'id="sec-held"' not in html  # empty sections are hidden
    new = client.get("/personal/new").text
    head = new.split("<form")[0]
    assert 'type="submit" form="newtask"' in head and 'id="newtask"' in new
    assert new.count("<button type=\"submit\"") == 1
