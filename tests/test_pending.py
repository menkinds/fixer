import pytest
from fastapi.testclient import TestClient

from app import db
from app.app import create_app

KEY_MUSE, KEY_LUCY, KEY_OWNER = "fake-pend-muse-111", "fake-pend-lucy-222", "fake-pend-owner-333"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path / "d"))
    monkeypatch.setenv("FIXER_PENDING_KEYS", f"muse:{KEY_MUSE}, lucy:{KEY_LUCY},owner:{KEY_OWNER}")
    return TestClient(create_app())


def ask(lane="personal", route=None):
    q = db.create_lucy_question(lane, "lara" if lane == "personal" else "motoko", "질문 제목", None, None, None, None)
    if route:
        with db.immediate() as conn:
            conn.execute("UPDATE questions SET route_to = ? WHERE id = ?", (route, q["id"]))
    return q["id"]


def get(client, key=KEY_MUSE, bearer=True):
    if key is None:
        return client.get("/agent-pending")
    if bearer:
        return client.get("/agent-pending", headers={"Authorization": f"Bearer {key}"})
    return client.get("/agent-pending", params={"key": key})


def test_right_key_bearer_and_query(client):
    ask(route="muse")
    for bearer in (True, False):
        r = get(client, bearer=bearer)
        assert r.status_code == 200
        assert r.json()["agent"] == "muse" and r.json()["open"] == 1
        assert r.headers["cache-control"] == "no-store"


def test_wrong_and_missing_key(client):
    assert get(client, "nope").status_code == 401
    assert get(client, None).status_code == 401
    assert get(client, "nope").text.count("nope") == 0
    assert get(client, KEY_OWNER).status_code == 401  # owner is not supported


def test_empty_config_404(client, monkeypatch):
    monkeypatch.setenv("FIXER_PENDING_KEYS", "")
    assert get(client).status_code == 404


def test_only_three_fields_and_hash_changes(client):
    empty = get(client).json()
    assert set(empty) == {"agent", "open", "latest_id_hash"} and empty["open"] == 0 and empty["latest_id_hash"] == ""
    a = ask(route="muse")
    one = get(client).json()
    assert set(one) == {"agent", "open", "latest_id_hash"} and len(one["latest_id_hash"]) == 8
    assert a not in str(one)
    ask(route="muse")
    two = get(client).json()
    assert two["open"] == 2 and two["latest_id_hash"] != one["latest_id_hash"]


def test_count_follows_open_and_answer(client):
    q = ask(route="muse")
    ask()  # lucy level: not counted for muse
    ask(route="hermes")
    assert get(client).json()["open"] == 1
    db.close_question(q, "답")
    assert get(client).json()["open"] == 0


def test_key_decides_agent_and_lucy_level(client):
    ask(route="muse")
    ask()
    ask(route="lucy")
    r = get(client, KEY_LUCY).json()
    assert r["agent"] == "lucy" and r["open"] == 2


def test_lane_separation(client):
    ask("company", route="muse")
    ask("company")
    assert get(client).json()["open"] == 0  # muse is personal only
    assert get(client, KEY_LUCY).json()["open"] == 1  # lucy sees both lanes
