"""A big image must not make the hook answer 400, and a 4xx must not be retried."""
import io
import os

import pytest
from PIL import Image

from app import attachments, db, tachikoma
from tests.test_mcp_dispatch import HOOK_SECRET, client, env, hook, make, row  # noqa: F401


def big_jpeg(side=850) -> bytes:
    """A noisy JPEG (hard to compress, like a phone photo). side 850 gives about 650 KB."""
    im = Image.frombytes("RGB", (side, side), os.urandom(side * side * 3))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=90)
    return out.getvalue()


def test_643kb_jpeg_keeps_prompt_small(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    monkeypatch.delenv("FIXER_ATTACHMENT_INLINE_MAX_BYTES", raising=False)
    data = big_jpeg()
    assert 600_000 <= len(data) <= 700_000
    tid = make(client, title="see image", body="")
    attachments.add_many(tid, [("shot.jpg", data)])
    tachikoma.run_pass()
    assert len(hook.calls) == 1
    prompt = hook.calls[0]["body"]["prompt"]
    assert len(prompt.encode()) < tachikoma.PROMPT_MAX_BYTES
    assert len(hook.calls[0]["body"]["prompt"]) < 100_000
    assert row(env, tid)["dispatch_status"] == "sent"


def test_too_big_image_gets_note_not_base64(client, env, monkeypatch):
    tid = db.create_task("personal", "t")["id"]
    attachments.add_many(tid, [("shot.jpg", big_jpeg())])
    monkeypatch.setenv("FIXER_ATTACHMENT_INLINE_MAX_BYTES", "500")
    p = attachments.prompt_section(tid, inline=True)
    assert "```base64" not in p and "too large" in p and len(p) < 2000


def test_total_prompt_guard_falls_back_to_links(client, env, monkeypatch):
    tid = db.create_task("personal", "t")["id"]
    attachments.add_many(tid, [("a.jpg", big_jpeg(300))])
    monkeypatch.setenv("FIXER_ATTACHMENT_INLINE_MAX_BYTES", "5000000")
    monkeypatch.setattr(tachikoma, "PROMPT_MAX_BYTES", 5000)
    out = tachikoma._outgoing_prompt("hello", tid)
    assert "```base64" not in out and "/api/attachments/" in out


def test_4xx_is_not_retried_and_is_explained(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    hook.status = 400
    hook.body = b'{"error": "prompt too large"}'
    tid = make(client)
    tachikoma.run_pass()
    r = row(env, tid)
    assert len(hook.calls) == 1
    assert r["status"] == "escalated" and r["retry_count"] >= 3 and r["next_attempt_at"] is None
    assert "HTTPError 400" in r["dispatch_note"] and "prompt too large" in r["dispatch_note"]
    assert "request" in r["dispatch_note"] and HOOK_SECRET not in r["dispatch_note"]
    tachikoma.run_pass()
    assert len(hook.calls) == 1


def test_5xx_still_retries(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    hook.status = 502
    tid = make(client)
    tachikoma.run_pass()
    assert row(env, tid)["status"] != "escalated" and row(env, tid)["retry_count"] == 1


def test_ui_shows_reason(client, env, hook, monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")
    hook.status = 400
    tid = make(client)
    tachikoma.run_pass()
    r = client.get(f"/personal/tasks/{tid}")
    assert r.status_code == 200 and "재시도하지 않았어요" in r.text
