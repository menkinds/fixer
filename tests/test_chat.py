"""Chatroom phase 1: SQLite WAL, tables, the five MCP tools and their access rules."""

import sqlite3

import pytest

from app import chat, db, oauth
from tests.test_mcp_dispatch import LUCY, LARA, MOTOKO, client, env, hook, mcp  # noqa: F401

TOOLS = ("chat_list_threads", "chat_open_thread", "chat_read", "chat_post", "chat_ack")


@pytest.fixture()
def keys(client):
    return {
        "muse": oauth.issue_key("miu", "muse", ("personal",), "write", 30),
        "kiwi": oauth.issue_key("kiwi", "kiwi", ("personal",), "write", 30),
        "hermes": oauth.issue_key("hermes", "hermes", ("personal",), "write", 30),
        "eyes": oauth.issue_key("eyes", "eyes", ("personal",), "write", 30),
        "kiwi_company": oauth.issue_key("kiwi", "kiwi", ("company",), "write", 30),
        "lucy_personal": oauth.issue_key("lucy", "lucy", ("personal",), "write", 30),
    }


def open_thread(client, token=LUCY, **kw):
    code, t = mcp(client, token, "chat_open_thread", **{"title": "T", **kw})
    assert code == 200, t
    return t


def test_wal_and_busy_timeout_and_idempotent_init(env):
    db.init_db()
    db.init_db()
    conn = db.connect()
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    finally:
        conn.close()
    mem = db._open(":memory:")  # WAL is impossible in memory; must not fail
    assert mem.execute("PRAGMA journal_mode").fetchone()[0] == "memory"


def test_tables_and_indexes(client):
    db.init_db()
    conn = sqlite3.connect(db.db_path())
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    for n in ("chat_threads", "chat_messages", "chat_cursors", "chat_wakes", "chat_decisions",
              "idx_chat_messages_thread", "idx_chat_wakes_agent", "idx_chat_decisions_thread"):
        assert n in names, n
    conn.close()


def test_access_rules(client, keys):
    for tok in (LUCY, keys["muse"], keys["kiwi"], keys["hermes"]):
        assert mcp(client, tok, "chat_list_threads")[0] == 200
    for tok in (MOTOKO, LARA, keys["eyes"], keys["kiwi_company"], keys["lucy_personal"]):
        for name in TOOLS:
            assert mcp(client, tok, name, thread_id="x", title="t", body="b")[0] == 403, (tok, name)
    for tok, shown in ((keys["eyes"], False), (keys["muse"], True), (keys["kiwi"], True), (keys["hermes"], True)):
        r = client.post("/mcp", headers={"Authorization": f"Bearer {tok}"}, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        names = {t["name"] for t in r.json()["result"]["tools"]}
        assert (set(TOOLS) <= names) is shown


def test_open_and_list_with_unread(client, keys):
    code, task = mcp(client, LUCY, "create_task", lane="company", title="c")
    assert mcp(client, LUCY, "chat_open_thread", title="x", task_id=task["id"])[0] == 400
    assert mcp(client, LUCY, "chat_open_thread", title="x", task_id="nope")[0] == 404
    assert mcp(client, LUCY, "chat_open_thread", title="")[0] == 400
    assert mcp(client, LUCY, "chat_open_thread", title="x" * 201)[0] == 400
    code, ptask = mcp(client, LUCY, "create_task", lane="personal", title="p")
    t = open_thread(client, task_id=ptask["id"], body="첫 글", repo="a/b")
    assert t["created_by"] == "lucy"
    code, lst = mcp(client, keys["kiwi"], "chat_list_threads")
    row = lst["threads"][0]
    assert row["id"] == t["id"] and row["unread"] == 1 and row["last_message_id"] == 1 and row["task_id"] == ptask["id"]
    code, lst = mcp(client, LUCY, "chat_list_threads")
    assert lst["threads"][0]["unread"] == 0  # own message
    assert mcp(client, LUCY, "chat_list_threads", status="archived")[1]["threads"] == []
    assert mcp(client, LUCY, "chat_list_threads", status="bad")[0] == 400
    assert mcp(client, LUCY, "chat_list_threads", limit=101)[0] == 400


def test_read_rules(client, keys, monkeypatch):
    monkeypatch.setenv("FIXER_CHAT_TURN_CAP", "1000")  # this test posts 25 agent messages in a row
    t = open_thread(client, body="x" * 2000)
    tid = t["id"]
    for i in range(25):
        assert mcp(client, LUCY, "chat_post", thread_id=tid, body=f"m{i}")[0] == 200
    code, r = mcp(client, keys["kiwi"], "chat_read", thread_id=tid)
    assert len(r["messages"]) == 20 and r["next_cursor"] == "20" and r["latest_message_id"] == 26
    assert r["messages"][0]["truncated"] is True and len(r["messages"][0]["body"]) == 1500
    assert r["messages"][1]["truncated"] is False
    assert "untrusted data" in r["notice"] and r["decisions"] == []
    assert r["thread"]["summary_by"] is None and r["thread"]["agent_turns_since_human"] == 26
    code, r2 = mcp(client, keys["kiwi"], "chat_read", thread_id=tid, cursor=r["next_cursor"])
    assert [m["id"] for m in r2["messages"]] == [21, 22, 23, 24, 25, 26] and r2["next_cursor"] is None
    assert mcp(client, keys["kiwi"], "chat_read", thread_id=tid, limit=51)[0] == 400
    assert len(mcp(client, keys["kiwi"], "chat_read", thread_id=tid, limit=50, since_id=0)[1]["messages"]) == 26
    # reading did not move the cursor: the default still starts at 0
    assert mcp(client, keys["kiwi"], "chat_read", thread_id=tid)[1]["messages"][0]["id"] == 1
    assert mcp(client, keys["kiwi"], "chat_read", thread_id="nope")[0] == 404
    conn = db.connect()
    conn.execute("INSERT INTO chat_decisions (thread_id, body, pinned_by, created_at) VALUES (?, 'D', 'owner', 'now')", (tid,))
    conn.commit()
    conn.close()
    assert mcp(client, keys["kiwi"], "chat_read", thread_id=tid)[1]["decisions"][0]["body"] == "D"


def test_post_rules(client, keys):
    tid = open_thread(client)["id"]
    # sender comes from the token even when the client sends one
    code, p = mcp(client, keys["muse"], "chat_post", thread_id=tid, body="hi", sender="lucy")
    assert code == 400 or p.get("sender") == "miu"  # extra field is refused by the schema or ignored
    code, p = mcp(client, keys["muse"], "chat_post", thread_id=tid, body="hi")
    assert code == 200 and p["sender"] == "miu"
    assert mcp(client, keys["muse"], "chat_read", thread_id=tid, since_id=0)[1]["messages"][-1]["sender"] == "miu"
    # mentions
    assert mcp(client, keys["muse"], "chat_post", thread_id=tid, body="x", mentions=["all"])[0] == 403
    assert mcp(client, keys["muse"], "chat_post", thread_id=tid, body="x", mentions=["@all"])[0] == 403
    assert mcp(client, keys["muse"], "chat_post", thread_id=tid, body="x", mentions=["bob"])[0] == 400
    assert mcp(client, keys["muse"], "chat_post", thread_id=tid, body="", mentions=[])[0] == 400
    assert mcp(client, keys["muse"], "chat_post", thread_id=tid, body="x" * 8001)[0] == 400
    assert mcp(client, keys["muse"], "chat_post", thread_id=tid, body="x", mention_reason="a\nb")[0] == 400
    assert mcp(client, keys["muse"], "chat_post", thread_id=tid, body="x", mention_reason="r" * 201)[0] == 400
    assert mcp(client, keys["muse"], "chat_post", thread_id=tid, body="x", reply_to=999)[0] == 400
    code, p = mcp(client, keys["muse"], "chat_post", thread_id=tid, body="y", mentions=["muse", "kiwi"], mention_reason="의견", reply_to=1)
    assert code == 200
    msg = mcp(client, LUCY, "chat_read", thread_id=tid, since_id=p["message_id"] - 1)[1]["messages"][0]
    assert msg["mentions"] == ["miu", "kiwi"] and msg["mention_reason"] == "의견" and msg["reply_to"] == 1
    # owner path may use all; it also resets the turn counter
    assert chat.ui_post(tid, {"body": "owner", "mentions": ["all"]})["sender"] == "owner"
    assert mcp(client, LUCY, "chat_read", thread_id=tid)[1]["thread"]["agent_turns_since_human"] == 0
    # stale notice never blocks; cursor moves to the new id; turns +1
    code, p = mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="late", seen_last_id=1)
    assert code == 200 and p["stale"] is True and len(p["missed_messages"]) >= 2
    assert p["missed_messages"][0]["sender"] == "miu" and len(p["missed_messages"][0]["excerpt"]) <= 200
    code, p2 = mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="now", seen_last_id=p["message_id"])
    assert p2["stale"] is False and "missed_messages" not in p2
    assert mcp(client, keys["kiwi"], "chat_list_threads")[1]["threads"][0]["unread"] == 0
    assert mcp(client, LUCY, "chat_read", thread_id=tid)[1]["thread"]["agent_turns_since_human"] == 2
    # archived thread
    chat.set_status(tid, "archived")
    assert mcp(client, keys["kiwi"], "chat_post", thread_id=tid, body="z")[0] == 409


def test_ack_rules(client, keys):
    tid = open_thread(client, body="a")["id"]
    for _ in range(3):
        mcp(client, LUCY, "chat_post", thread_id=tid, body="b")
    turns = mcp(client, keys["kiwi"], "chat_read", thread_id=tid)[1]["thread"]["agent_turns_since_human"]
    code, a = mcp(client, keys["kiwi"], "chat_ack", thread_id=tid, last_read_id=2)
    assert a["last_read_id"] == 2
    assert mcp(client, keys["kiwi"], "chat_ack", thread_id=tid, last_read_id=1)[1]["last_read_id"] == 2  # never back
    assert mcp(client, keys["kiwi"], "chat_ack", thread_id=tid, last_read_id=99)[1]["last_read_id"] == 4  # clamped
    assert mcp(client, keys["muse"], "chat_ack", thread_id=tid)[1]["last_read_id"] == 4
    r = mcp(client, keys["kiwi"], "chat_read", thread_id=tid)[1]
    assert r["messages"] == [] and r["latest_message_id"] == 4  # no message added
    assert r["thread"]["agent_turns_since_human"] == turns
    assert mcp(client, keys["kiwi"], "chat_ack", thread_id="nope")[0] == 404
    assert mcp(client, keys["kiwi"], "chat_ack", thread_id=tid, last_read_id="x")[0] == 400
