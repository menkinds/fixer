"""Chatroom phase 3: pinned decisions, secret guard, task from a message."""

import pytest

from app import chat, db, oauth
from tests.test_chat import keys, open_thread  # noqa: F401
from tests.test_mcp_dispatch import LUCY, LARA, client, env, hook, mcp  # noqa: F401

CROSS = {"Sec-Fetch-Site": "cross-site"}
SECRETS = ["Bearer abcdefghijklmnop1234", "ghp_abcdefghij1234", "gho_abcdefghij1234", "ghu_abcdefghij1234", "ghs_abcdefghij1234",
           "github_pat_abcdefghij12", "sk-abcdefghij1234", "sk-ant-abcdefghij1234", "xoxb-abcdefghij1", "xoxp-abcdefghij1",
           "AKIAABCDEFGHIJKL", "-----BEGIN RSA PRIVATE KEY-----", "eyJhbGciOi.eyJzdWIiOi.abcdefgh",
           "password=hunter22", "passwd=hunter22", "pw: hunter22", "token=abcdef", "secret=abcdef", "api_key=abcdef",
           "api-key=abcdef", "client_secret=abcdef"]


def decisions(tid):
    c = db.connect()
    try:
        return [dict(r) for r in c.execute("SELECT * FROM chat_decisions WHERE thread_id = ?", (tid,))]
    finally:
        c.close()


def test_pin_roles_and_read(client, keys):
    tid = open_thread(client)["id"]
    code, out = mcp(client, LUCY, "chat_pin_decision", thread_id=tid, body="결정 하나")
    assert code == 200 and out["pinned_by"] == "lucy" and "untrusted" in out["notice"]
    for k in ("muse", "kiwi", "hermes", "eyes"):
        assert mcp(client, keys[k], "chat_pin_decision", thread_id=tid, body="x")[0] == 403
    assert mcp(client, LARA, "chat_pin_decision", thread_id=tid, body="x")[0] == 403
    assert client.post(f"/chat/{tid}/decisions", data={"body": "주인 결정"}, follow_redirects=False).status_code == 303
    page = client.get(f"/chat/{tid}").text
    assert "결정 하나" in page and "주인 결정" in page
    _, r = mcp(client, LUCY, "chat_read", thread_id=tid)
    assert [d["pinned_by"] for d in r["decisions"]] == ["lucy", "owner"]
    assert r["messages"] == []


def test_pin_message_and_errors(client):
    a, b = open_thread(client, body="첫 글")["id"], open_thread(client, body="다른")["id"]
    ma = mcp(client, LUCY, "chat_read", thread_id=a, since_id=0)[1]["messages"][0]["id"]
    mb = mcp(client, LUCY, "chat_read", thread_id=b, since_id=0)[1]["messages"][0]["id"]
    assert mcp(client, LUCY, "chat_pin_decision", thread_id=a, message_id=mb)[0] == 400
    assert mcp(client, LUCY, "chat_pin_decision", thread_id=a, message_id=ma)[0] == 200
    assert decisions(a)[0]["body"] == "첫 글"
    assert mcp(client, LUCY, "chat_pin_decision", thread_id=a)[0] == 400
    assert mcp(client, LUCY, "chat_pin_decision", thread_id=a, body="x" * 2001)[0] == 400
    client.post(f"/chat/{a}/status", data={"status": "archived"})
    assert mcp(client, LUCY, "chat_pin_decision", thread_id=a, body="y")[0] == 409
    assert client.post(f"/chat/{a}/decisions", data={"body": "y"}).status_code == 409


def test_pin_adds_no_message_or_wake(client):
    tid = open_thread(client)["id"]
    mcp(client, LUCY, "chat_pin_decision", thread_id=tid, body="@miu 확인")
    c = db.connect()
    try:
        assert c.execute("SELECT COUNT(*) FROM chat_messages").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM chat_wakes").fetchone()[0] == 0
        assert c.execute("SELECT agent_turns_since_human FROM chat_threads").fetchone()[0] == 0
    finally:
        c.close()


def test_unpin(client):
    tid = open_thread(client)["id"]
    mcp(client, LUCY, "chat_pin_decision", thread_id=tid, body="d")
    did = decisions(tid)[0]["id"]
    assert client.post(f"/chat/{tid}/decisions/{did}/delete", headers=CROSS).status_code == 403
    assert decisions(tid)
    assert client.post(f"/chat/{tid}/decisions/{did}/delete", follow_redirects=False).status_code == 303
    assert not decisions(tid)
    assert client.post(f"/chat/{tid}/decisions", data={"body": "x"}, headers=CROSS).status_code == 403


@pytest.mark.parametrize("text", SECRETS)
def test_secret_rejected(client, text):
    tid = open_thread(client)["id"]
    code, out = mcp(client, LUCY, "chat_pin_decision", thread_id=tid, body=f"메모 {text} 끝")
    assert code == 400 and "비밀값으로 보이는 글은 고정할 수 없습니다." in str(out) and text not in str(out)
    assert not decisions(tid)


def test_secret_env_value_and_normal_text(client, monkeypatch):
    tid = open_thread(client)["id"]
    monkeypatch.setenv(chat_secret_key(), "zzvalue-12345")
    assert mcp(client, LUCY, "chat_pin_decision", thread_id=tid, body="값 zzvalue-12345")[0] == 400
    assert mcp(client, LUCY, "chat_pin_decision", thread_id=tid, body="토큰 정책은 월요일에 정한다")[0] == 200
    assert chat.looks_like_secret("그냥 글") is False


def chat_secret_key():
    from app.config import SECRET_KEYS
    return sorted(SECRET_KEYS)[0]


def test_create_task(client, keys):
    tid = open_thread(client, title="제목", body="이걸 고쳐 주세요")["id"]
    mid = mcp(client, LUCY, "chat_read", thread_id=tid, since_id=0)[1]["messages"][0]["id"]
    code, out = mcp(client, LUCY, "chat_create_task", thread_id=tid, message_id=mid)
    assert code == 200 and out["linked"] is True and out["thread_id"] == tid and "untrusted" in out["notice"]
    task = db.get_task(out["task_id"])
    assert task["lane"] == "personal" and task["triage"] == "now" and task["title"] == "[FIXER] 대화방: 제목"
    assert "이걸 고쳐 주세요" in task["prompt"] and "신뢰할 수 없는" in task["prompt"] and tid in task["prompt"]
    t = chat.ui_thread(tid)
    assert t["task_id"] == out["task_id"]
    msgs = chat.ui_messages(tid, 100, 0)
    assert [m["kind"] for m in msgs] == ["message", "system"] and msgs[1]["body"].startswith(f"작업 {out['task_id'][:8]}")
    out2 = mcp(client, keys["kiwi"], "chat_create_task", thread_id=tid, title="두번째", prompt="p")[1]
    assert out2["linked"] is False and chat.ui_thread(tid)["task_id"] == out["task_id"]
    assert mcp(client, LARA, "chat_create_task", thread_id=tid)[0] == 403
    assert mcp(client, keys["eyes"], "chat_create_task", thread_id=tid)[0] == 403
    assert mcp(client, keys["hermes"], "chat_create_task", thread_id=tid, title="h", prompt="p")[0] == 200
    assert mcp(client, keys["hermes"], "chat_create_task", thread_id=tid, title="h", prompt="p", triage="later")[0] == 403
    assert mcp(client, keys["muse"], "chat_create_task", thread_id=tid, title="m", prompt="p")[0] == 200


def test_create_task_secret_message_refused(client):
    tid = open_thread(client, body="token=abcdef123")["id"]
    mid = mcp(client, LUCY, "chat_read", thread_id=tid, since_id=0)[1]["messages"][0]["id"]
    assert mcp(client, LUCY, "chat_create_task", thread_id=tid, message_id=mid)[0] == 400
    assert mcp(client, LUCY, "chat_create_task", thread_id=tid, message_id=mid, prompt="내 프롬프트")[0] == 200


def test_create_task_ui(client):
    tid = open_thread(client, body="UI 글")["id"]
    mid = mcp(client, LUCY, "chat_read", thread_id=tid, since_id=0)[1]["messages"][0]["id"]
    url = f"/chat/{tid}/messages/{mid}/task"
    assert client.post(url, data={"title": "t"}, headers=CROSS).status_code == 403
    r = client.post(url, data={"title": "UI 작업", "repo": "", "prompt": ""}, follow_redirects=False)
    assert r.status_code == 303
    t = chat.ui_thread(tid)
    assert t["task_id"] and "UI 글" in db.get_task(t["task_id"])["prompt"]
    page = client.get(f"/chat/{tid}").text
    assert "작업으로 만들기" in page and "결정 고정" in page and "UI 작업" in page
