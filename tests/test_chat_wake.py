"""Chatroom phase 2: body mentions, wake rows, /agent-pending chat fields, Lucy webhook, loop guards."""

import json

import pytest

from app import chat, db, oauth
from tests.test_flow import webhook_on, wh  # noqa: F401
from tests.test_mcp_dispatch import LUCY, client, env, hook, mcp  # noqa: F401


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(chat, "COOLDOWN_MIN", 0)  # most tests post twice in the same second
    monkeypatch.setenv("FIXER_PENDING_PUBLIC_AGENTS", "muse,kiwi")
    monkeypatch.setenv("FIXER_PENDING_KEYS", "lucy:fake-lucy-key,hermes:fake-hermes-key,muse:fake-muse-key")


@pytest.fixture()
def keys(client):
    return {n: oauth.issue_key(n, n, ("personal",), "write", 30) for n in ("muse", "kiwi", "hermes")}


def thread(client, **kw):
    code, t = mcp(client, LUCY, "chat_open_thread", title="T", **kw)
    assert code == 200
    return t["id"]


def wakes():
    conn = db.connect()
    try:
        rows = conn.execute("SELECT agent, status, message_id FROM chat_wakes ORDER BY id").fetchall()
    finally:
        conn.close()
    return [(r[0], r[1]) for r in rows]


def msg_mentions(mid):
    conn = db.connect()
    try:
        return json.loads(conn.execute("SELECT mentions FROM chat_messages WHERE id = ?", (mid,)).fetchone()[0])
    finally:
        conn.close()


def pend(client, agent, key=None):
    if key:  # a keyed call names no agent: the key picks it
        return client.get("/agent-pending", headers={"Authorization": f"Bearer {key}"}).json()
    return client.get("/agent-pending", params={"agent": agent}).json()


def test_mention_parsing():
    assert chat._mentions(None, "lucy", "hi @Muse and @kiwi, @hermes. a@lucy.com x@kiwi mail@miu.io @lucyx") == ["miu", "kiwi", "hermes"]
    assert chat._mentions(["@miu", "kiwi"], "lucy", "@miu @owner") == ["miu", "kiwi", "owner"]
    assert chat._mentions(None, "owner", "@ALL") == ["all"]
    with pytest.raises(db.TaskError) as e:
        chat._mentions(None, "kiwi", "hello @all")
    assert e.value.code == 403


def test_body_mentions_stored_and_all_403(client, keys):
    tid = thread(client)
    code, r = mcp(client, LUCY, "chat_post", thread_id=tid, body="hey @muse look", mentions=["kiwi"])
    assert code == 200 and msg_mentions(r["message_id"]) == ["kiwi", "miu"]
    assert mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="@all wake up")[0] == 403
    assert mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="x", mentions=["all"])[0] == 403


def test_wake_rules(client, keys):
    tid = thread(client)
    mcp(client, LUCY, "chat_post", thread_id=tid, body="no mention")
    assert wakes() == []
    mcp(client, LUCY, "chat_post", thread_id=tid, body="@lucy me", mentions=["miu"])  # sender not woken
    assert wakes() == [("miu", "pending")]
    _, r = mcp(client, LUCY, "chat_post", thread_id=tid, body="again @miu")  # coalesce
    conn = db.connect()
    row = conn.execute("SELECT message_id FROM chat_wakes WHERE agent = 'miu'").fetchone()
    conn.close()
    assert wakes() == [("miu", "pending")] and row[0] == r["message_id"]
    _, k = mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="kiwi says")
    mcp(client, keys["hermes"], "chat_post", thread_id=tid, body="reply", reply_to=k["message_id"])
    assert ("kiwi", "pending") in wakes()
    n = len(wakes())
    mcp(client, keys["hermes"], "chat_post", thread_id=tid, body="self", reply_to=k["message_id"] + 1)  # own message
    assert len(wakes()) == n


def test_owner_all_wakes_agents_except_sender(client, keys):
    tid = thread(client)
    client.post(f"/chat/{tid}/reply", data={"body": "@all hello"})
    assert sorted(a for a, _ in wakes()) == ["hermes", "kiwi", "lucy", "miu"]


def test_paused_thread_and_room_no_wakes(client, keys):
    tid = thread(client)
    client.post(f"/chat/{tid}/status", data={"status": "paused"})
    code, _ = mcp(client, LUCY, "chat_post", thread_id=tid, body="@miu x")
    assert code == 200 and wakes() == []
    client.post(f"/chat/{tid}/status", data={"status": "open"})
    client.post("/chat/room", data={"paused": "1"})
    assert "대화방 전체 다시 시작" in client.get("/chat").text
    mcp(client, LUCY, "chat_post", thread_id=tid, body="@miu x")
    assert wakes() == []
    client.post("/chat/room", data={"paused": "0"})
    assert "대화방 전체 멈춤" in client.get("/chat").text
    mcp(client, LUCY, "chat_post", thread_id=tid, body="@miu x")
    assert wakes() == [("miu", "pending")]


def test_room_switch_needs_same_site(client):
    assert client.post("/chat/room", data={"paused": "1"}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert not chat.room_paused()


def test_pending_fields(client, keys):
    old = pend(client, "kiwi")
    assert {"agent", "open", "latest_id_hash"} <= set(old) and old["chat_unread"] == 0 and old["chat_hash"] == ""
    assert old["chat_latest_thread_id"] is None
    tid = thread(client)
    mcp(client, LUCY, "chat_post", thread_id=tid, body="secret text @kiwi @muse")
    mcp(client, LUCY, "chat_post", thread_id=tid, body="none")
    pub = pend(client, "kiwi")
    assert pub["chat_unread"] == 1 and len(pub["chat_hash"]) == 8 and pub["chat_latest_thread_id"] is None
    assert "secret" not in str(pub) and pub["open"] == 0 and pub["latest_id_hash"] == ""
    assert pend(client, "muse")["chat_unread"] == 1  # muse -> miu
    keyed = pend(client, "muse", "fake-muse-key")
    assert keyed["chat_latest_thread_id"] == tid and "secret" not in str(keyed)
    assert pend(client, "hermes", "fake-hermes-key")["chat_unread"] == 0
    assert mcp(client, keys["kiwi"], "chat_ack", thread_id=tid)[0] == 200
    assert pend(client, "kiwi")["chat_unread"] == 0 and pend(client, "kiwi")["chat_hash"] == ""
    _, k = mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="k")
    mcp(client, LUCY, "chat_post", thread_id=tid, body="r", reply_to=k["message_id"])
    assert pend(client, "kiwi")["chat_unread"] == 1
    mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="k2")
    assert pend(client, "kiwi")["chat_unread"] == 0


def test_pending_ignores_paused_thread(client, keys):
    tid = thread(client)
    mcp(client, LUCY, "chat_post", thread_id=tid, body="@kiwi")
    client.post(f"/chat/{tid}/status", data={"status": "paused"})
    assert pend(client, "kiwi")["chat_unread"] == 0


def test_wakes_done_on_ack_and_read(client, keys):
    tid = thread(client)
    mcp(client, LUCY, "chat_post", thread_id=tid, body="@kiwi")
    mcp(client, keys["kiwi"], "chat_read", thread_id=tid)  # cursor not moved: still open
    assert wakes() == [("kiwi", "pending")]
    mcp(client, keys["kiwi"], "chat_ack", thread_id=tid)
    assert wakes() == [("kiwi", "done")]
    mcp(client, LUCY, "chat_post", thread_id=tid, body="@kiwi again")
    assert wakes() == [("kiwi", "done"), ("kiwi", "pending")]


def test_lucy_webhook(client, keys, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    monkeypatch.setenv("FIXER_CHAT_TURN_CAP", "1000")
    monkeypatch.setenv("FIXER_MIU_FIRST_EVENTS", "1")
    tid = thread(client)
    mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="no mention")
    mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="@miu not lucy")
    assert wh.calls == []
    _, a = mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="TOPSECRETBODY @lucy", mention_reason="need review")
    assert len(wh.calls) == 1
    b = wh.calls[0]["body"]
    assert b["event"] == "chat_mentioned" and b["thread_id"] == tid and b["message_id"] == a["message_id"]
    assert b["mention_reason"] == "need review" and b["notice"] == chat.NOTICE
    assert b["event_id"].startswith(f"chat_mentioned:{tid}:") and "first" not in b and "TOPSECRETBODY" not in str(b)
    mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="@lucy again")  # coalesced: no second event
    assert len(wh.calls) == 1
    _, lm = mcp(client, LUCY, "chat_post", thread_id=tid, body="hi")
    mcp(client, keys["hermes"], "chat_post", thread_id=tid, body="reply", reply_to=lm["message_id"])
    assert len(wh.calls) == 2


def test_no_webhook_when_room_paused(client, keys, wh, monkeypatch):
    webhook_on(monkeypatch, wh)
    tid = thread(client)
    client.post("/chat/room", data={"paused": "1"})
    mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="@lucy")
    assert wh.calls == []


def test_turn_cap_pauses_once(client, keys):
    tid = thread(client)
    for i in range(6):
        assert mcp(client, LUCY if i % 2 else keys["kiwi"], "chat_post", thread_id=tid, body=f"m{i}")[0] == 200
    assert chat.ui_thread(tid)["status"] == "paused"
    sysmsgs = [m for m in chat.ui_messages(tid, 100, 0) if m["kind"] == "system"]
    assert len(sysmsgs) == 1 and sysmsgs[0]["sender"] == "system" and sysmsgs[0]["body"] == chat.TURN_CAP_NOTE
    mcp(client, LUCY, "chat_post", thread_id=tid, body="@kiwi more")
    assert wakes() == [] and len([m for m in chat.ui_messages(tid, 100, 0) if m["kind"] == "system"]) == 1
    client.post(f"/chat/{tid}/status", data={"status": "open"})
    assert chat.ui_thread(tid)["agent_turns_since_human"] == 0


def test_owner_post_resets_turns(client, keys):
    tid = thread(client)
    for i in range(5):
        mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body=f"m{i}")
    client.post(f"/chat/{tid}/reply", data={"body": "stop"})
    mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="again")
    assert chat.ui_thread(tid)["status"] == "open"


def test_hourly_cap_and_cooldown(client, keys, monkeypatch):
    monkeypatch.setenv("FIXER_CHAT_WAKE_HOURLY_CAP", "2")
    ids = [thread(client) for _ in range(3)]
    for tid in ids:
        mcp(client, LUCY, "chat_post", thread_id=tid, body="@kiwi")
    assert wakes() == [("kiwi", "pending")] * 2
    assert pend(client, "kiwi")["chat_unread"] == 3  # still visible to polling
    monkeypatch.setattr(chat, "COOLDOWN_MIN", 2)
    monkeypatch.setenv("FIXER_CHAT_WAKE_HOURLY_CAP", "50")
    mcp(client, keys["kiwi"], "chat_ack", thread_id=ids[0])
    mcp(client, LUCY, "chat_post", thread_id=ids[0], body="@kiwi soon")  # inside the 2 minute cooldown
    assert wakes() == [("kiwi", "done"), ("kiwi", "pending")]


def test_notice_in_all_responses(client, keys):
    tid = thread(client)
    for name, args in (("chat_list_threads", {}), ("chat_read", {"thread_id": tid}),
                       ("chat_post", {"thread_id": tid, "body": "x"}), ("chat_ack", {"thread_id": tid}),
                       ("chat_open_thread", {"title": "n"})):
        code, out = mcp(client, LUCY, name, **args)
        assert code == 200 and out["notice"] == chat.NOTICE, name
