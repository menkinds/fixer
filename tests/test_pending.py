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
    assert set(empty) == {"agent", "open", "latest_id_hash", "chat_unread", "chat_hash", "chat_latest_thread_id"} and empty["open"] == 0 and empty["latest_id_hash"] == ""
    a = ask(route="muse")
    one = get(client).json()
    assert set(one) == {"agent", "open", "latest_id_hash", "chat_unread", "chat_hash", "chat_latest_thread_id"} and len(one["latest_id_hash"]) == 8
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


def pub(client, monkeypatch, public="muse", keys=None, agent="muse", key=None, bearer=False):
    monkeypatch.setenv("FIXER_PENDING_PUBLIC_AGENTS", public)
    if keys is not None:
        monkeypatch.setenv("FIXER_PENDING_KEYS", keys)
    params = {"agent": agent}
    if key and not bearer:
        params["key"] = key
    headers = {"Authorization": f"Bearer {key}"} if key and bearer else {}
    return client.get("/agent-pending", params=params, headers=headers)


def test_public_no_key_three_fields(client, monkeypatch):
    q = ask(route="muse")
    r = pub(client, monkeypatch)
    assert r.status_code == 200
    assert set(r.json()) == {"agent", "open", "latest_id_hash", "chat_unread", "chat_hash", "chat_latest_thread_id"}
    assert r.json()["agent"] == "muse" and r.json()["open"] == 1 and q not in r.text


def test_public_with_empty_keys(client, monkeypatch):
    assert pub(client, monkeypatch, keys="").status_code == 200


def test_not_public_agent_needs_key(client, monkeypatch):
    assert pub(client, monkeypatch, agent="hermes").status_code == 401
    r = pub(client, monkeypatch, agent="hermes", keys="hermes:fake-pend-h-444", key="fake-pend-h-444", bearer=True)
    assert r.status_code == 200


def test_unknown_public_agent_404(client, monkeypatch):
    assert pub(client, monkeypatch, public="ghost", agent="ghost", keys="").status_code == 404


def test_public_empty_old_behavior(client, monkeypatch):
    assert pub(client, monkeypatch, public="").status_code == 401
    assert pub(client, monkeypatch, public="", keys="").status_code == 404
