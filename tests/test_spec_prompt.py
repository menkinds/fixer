import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app import db, spec_prompt, tachikoma
from tests.test_mcp_dispatch import (HOOK_SECRET, LARA, LUCY, client, env, hook, make, mcp, row)  # noqa: F401

PR = "https://github.com/menkinds/fixer/pull/99"
SAVE = spec_prompt.SAVE_HEADING
LLM_KEY = "fake-llm-key-QQQ777"


class FakeLLM:
    def __init__(self, status=200, body=None):
        self.status, self.body, self.calls = status, body, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                outer.calls.append({"path": self.path, "auth": self.headers.get("Authorization"),
                                    "body": json.loads(self.rfile.read(n))})
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                out = outer.body if outer.body is not None else b"{}"
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def llm():
    f = FakeLLM()
    yield f
    f.close()


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("FIXER_DISPATCH", "1")


def count_save(text):
    return text.count(SAVE)


def test_template_file_has_headings_rules_save():
    t = spec_prompt._template()
    for h in ("## Context", "## Requirements", "## Do not change", "## Definition of done (must be falsifiable)",
              "## Standard rules", SAVE, "## Report and PR description", "## .env.example rule"):
        assert h in t
    assert "README_CLAUDE.md" in spec_prompt.save_section()
    assert spec_prompt.save_section().count("\n") >= 7  # heading + intro + six steps


def test_ensure_save_idempotent():
    once = spec_prompt.ensure_save_section("Do the work.")
    assert count_save(once) == 1
    assert spec_prompt.ensure_save_section(once) == once
    own = "Do it.\n\nAt the end run /save and update README_CLAUDE.md."
    assert spec_prompt.ensure_save_section(own) == own


def test_lucy_spec_with_save_posted_once(client, env, hook, on):
    spec = "# Task: x\n\nDo it.\n\n" + spec_prompt.save_section() + "\n"
    tid = make(client, prompt=spec)
    tachikoma.run_pass()
    assert len(hook.calls) == 1
    sent = hook.calls[0]["body"]["prompt"]
    assert sent.startswith("# Task: x") and count_save(sent) == 1
    assert row(env, tid)["prompt"] == spec


def test_lucy_spec_without_save_gets_one(client, env, hook, on):
    tid = make(client, prompt="# Task: y\n\nDo it.")
    tachikoma.run_pass()
    sent = hook.calls[0]["body"]["prompt"]
    assert count_save(sent) == 1 and sent.startswith("# Task: y")
    r = row(env, tid)
    assert r["prompt"] == "# Task: y\n\nDo it." and r["sent_prompt"] == sent  # original untouched
    assert tachikoma.build_prompt(db.get_task(tid)) == sent  # second build: no second copy


def test_no_prompt_fills_template(client, env, hook, on):
    tid = make(client, title="Add dark mode", body="Owner wants it.\n1. Add a toggle\n- [ ] Toggle works",
               base="develop")
    tachikoma.run_pass()
    sent = hook.calls[0]["body"]["prompt"]
    assert sent != "Add dark mode" and "Add dark mode" in sent
    for part in ("menkinds/fixer", "develop", "Owner wants it.", "Add a toggle", "Toggle works",
                 "## Standard rules", "Use Lucide icons", "Do not change file permission bits", "Add tests and run them"):
        assert part in sent
    assert count_save(sent) == 1 and "{{" not in sent
    assert row(env, tid)["sent_prompt"] == sent


def test_empty_body_placeholder(client):
    t = db.create_task("personal", "Only a title", repo="menkinds/fixer")
    out = spec_prompt.fill_template(t)
    assert "no notes" in out and "Only a title" in out and "main" in out


def test_llm_off_zero_calls(client, env, hook, on, llm, monkeypatch):
    monkeypatch.setenv("FIXER_SPEC_LLM_URL", "")
    make(client, title="Plain job")
    tachikoma.run_pass()
    assert llm.calls == []
    assert "## Standard rules" in hook.calls[0]["body"]["prompt"]


def llm_ok(text):
    return json.dumps({"choices": [{"message": {"content": text}}]}).encode()


def test_llm_expands(client, env, hook, on, llm, monkeypatch):
    llm.body = llm_ok("# Task: Big spec\n\nLong ASD-STE100 text.")  # model dropped /save
    monkeypatch.setenv("FIXER_SPEC_LLM_URL", llm.url)
    monkeypatch.setenv("FIXER_SPEC_LLM_KEY", LLM_KEY)
    monkeypatch.setenv("FIXER_SPEC_LLM_MODEL", "m1")
    tid = make(client, title="Small")
    tachikoma.run_pass()
    assert len(llm.calls) == 1
    c = llm.calls[0]
    assert c["path"] == "/v1/chat/completions" and c["auth"] == f"Bearer {LLM_KEY}" and c["body"]["model"] == "m1"
    sent = hook.calls[0]["body"]["prompt"]
    assert sent.startswith("# Task: Big spec") and count_save(sent) == 1
    assert row(env, tid)["sent_prompt"] == sent
    assert HOOK_SECRET not in json.dumps(c["body"])


def test_llm_url_as_given_and_no_auth(llm, monkeypatch):
    llm.body = llm_ok("spec")
    monkeypatch.setenv("FIXER_SPEC_LLM_URL", llm.url + "/chat/completions")
    monkeypatch.delenv("FIXER_SPEC_LLM_KEY", raising=False)
    monkeypatch.delenv("FIXER_SPEC_LLM_MODEL", raising=False)
    assert spec_prompt.llm_expand("x") == "spec"
    assert llm.calls[0]["path"] == "/chat/completions"
    assert llm.calls[0]["auth"] is None and "model" not in llm.calls[0]["body"]


@pytest.mark.parametrize("status,body", [(500, b"{}"), (200, b"not json"), (200, b'{"choices": []}'),
                                          (200, llm_ok("  "))])
def test_llm_failure_falls_back(client, env, hook, on, llm, monkeypatch, caplog, status, body):
    llm.status, llm.body = status, body
    monkeypatch.setenv("FIXER_SPEC_LLM_URL", llm.url)
    monkeypatch.setenv("FIXER_SPEC_LLM_KEY", LLM_KEY)
    make(client, title="Fallback job")
    with caplog.at_level(logging.DEBUG):
        tachikoma.run_pass()
    sent = hook.calls[0]["body"]["prompt"]
    assert "Fallback job" in sent and "## Standard rules" in sent and count_save(sent) == 1
    assert LLM_KEY not in caplog.text and HOOK_SECRET not in caplog.text


def test_llm_unreachable_falls_back(client, env, hook, on, monkeypatch):
    monkeypatch.setenv("FIXER_SPEC_LLM_URL", "http://127.0.0.1:9")
    make(client, title="Down")
    tachikoma.run_pass()
    assert len(hook.calls) == 1 and "## Standard rules" in hook.calls[0]["body"]["prompt"]


def test_redispatch_reuses_sent_prompt(client, env, hook, on, llm, monkeypatch):
    llm.body = llm_ok("# Task: First\n\nText.")
    monkeypatch.setenv("FIXER_SPEC_LLM_URL", llm.url)
    hook.status = 500
    tid = make(client, title="Retry me")
    tachikoma.run_pass()  # send fails, sent_prompt is kept
    assert len(llm.calls) == 1 and row(env, tid)["retry_count"] == 1
    first = row(env, tid)["sent_prompt"]
    llm.body = llm_ok("# Task: Second\n\nOther.")
    hook.status = 200
    import sqlite3
    c = sqlite3.connect(env / "fixer.db")
    c.execute("UPDATE tasks SET next_attempt_at = '2000-01-01T00:00:00+00:00' WHERE id = ?", (tid,))
    c.commit()
    c.close()
    tachikoma.run_pass()
    assert len(llm.calls) == 1  # LLM not called again
    assert hook.calls[-1]["body"]["prompt"] == first and "First" in first


def test_edit_clears_stale_sent_prompt(client, env):
    t = db.create_task("personal", "A", repo="menkinds/fixer")
    db.set_sent_prompt(t["id"], "old")
    db.update_task(t["id"], {"triage": "later"})
    assert db.get_task(t["id"])["sent_prompt"] == "old"
    db.update_task(t["id"], {"body": "new notes"})
    assert db.get_task(t["id"])["sent_prompt"] is None


def test_timeout_and_base_defaults(client, env, hook, on):
    make(client, title="d1")
    tachikoma.run_pass()
    b = hook.calls[0]["body"]
    assert b["timeout_min"] == 45 and b["base"] == "main" and b["create_pr"] is True and b["thread"]


def test_task_values_in_payload(client, env, hook, on):
    make(client, title="t", timeout_min=60, base="develop")
    tachikoma.run_pass()
    b = hook.calls[0]["body"]
    assert b["timeout_min"] == 60 and b["base"] == "develop"


def test_env_timeout_used(client, env, hook, on, monkeypatch):
    monkeypatch.setenv("FIXER_HOOK_TIMEOUT_MIN", "90")
    make(client, title="t")
    tachikoma.run_pass()
    assert hook.calls[0]["body"]["timeout_min"] == 90


def test_env_timeout_validated(monkeypatch):
    from app import config
    for bad in ("5", "121", "x"):
        monkeypatch.setenv("FIXER_HOOK_TIMEOUT_MIN", bad)
        assert "FIXER_HOOK_TIMEOUT_MIN" in config.validate()


@pytest.mark.parametrize("bad", [5, 121, "abc", True, 1.5])
def test_timeout_range_rejected(client, env, bad):
    h = {"Authorization": f"Bearer {LUCY}"}
    r = client.post("/api/tasks", headers=h, json={"lane": "personal", "title": "x", "timeout_min": bad})
    assert r.status_code == 400
    ok = client.post("/api/tasks", headers=h, json={"lane": "personal", "title": "x"}).json()
    assert client.patch(f"/api/tasks/{ok['id']}", headers=h, json={"timeout_min": bad}).status_code == 400
    assert mcp(client, LUCY, "create_task", lane="personal", title="x", timeout_min=bad)[0] == 400
    assert mcp(client, LUCY, "update_task", id=ok["id"], timeout_min=bad)[0] == 400


def test_base_rules(client, env):
    assert db.norm_base("  ") is None and db.norm_base(None) is None
    assert db.norm_base(" feat/x-1.2 ") == "feat/x-1.2"
    with pytest.raises(db.TaskError):
        db.norm_base("bad branch;rm")


def test_mcp_30kb_prompt_full_flow(client, env, hook, on):
    big = "# Task: big\n\n" + ("Write short sentences. " * 1400)[:30000]
    assert len(big.encode()) >= 30000
    code, t = mcp(client, LUCY, "create_task", lane="personal", title="Big", triage="now",
                  repo="menkinds/fixer", prompt=big)
    assert code == 200 and t["prompt"] == big
    assert mcp(client, LUCY, "get_task", id=t["id"])[1]["prompt"] == big
    tachikoma.run_pass()
    sent = hook.calls[0]["body"]["prompt"]
    assert sent.startswith(big) and count_save(sent) == 1
    got = mcp(client, LUCY, "get_task", id=t["id"])[1]
    assert got["sent_prompt"] == sent and len(got["sent_prompt"]) > 30000
    # HTTP path too
    r = client.post("/api/tasks", headers={"Authorization": f"Bearer {LUCY}"},
                    json={"lane": "personal", "title": "Big2", "prompt": big})
    assert r.status_code == 201 and r.json()["prompt"] == big


def test_done_result_readable(client, env, hook, on):
    from app import scheduler
    tid = make(client, title="Finish")
    tachikoma.run_pass()
    jid = row(env, tid)["job_id"]
    summary = "Added the feature. " * 60
    hook.jobs[jid] = (200, {"status": "done", "pr_url": PR, "summary": summary})
    scheduler.poll_once()
    got = mcp(client, LUCY, "get_task", id=tid)[1]
    assert got["status"] == "done" and got["pr_url"] == PR
    assert got["result_note"].startswith("Added the feature.") and len(got["result_note"]) <= 500
    assert got["sent_prompt"]
    page = client.get(f"/personal/tasks/{tid}")
    assert "보낸 지시서" in page.text and "readonly" in page.text


def test_company_not_posted(client, env, hook, on):
    make(client, lane="company", title="co", repo="menkinds/fixer")
    tachikoma.run_pass()
    assert hook.calls == []


def test_web_forms_fields(client, env):
    new = client.get("/personal/new").text
    for part in ("작업 지시서", 'name="timeout_min"', 'name="base"', 'name="prompt"'):
        assert part in new
    r = client.post("/personal/tasks", data={"title": "w", "prompt": "spec", "timeout_min": "30", "base": "dev"},
                    follow_redirects=False)
    assert r.status_code == 303
    t = db.list_tasks("personal")[0]
    assert (t["prompt"], t["timeout_min"], t["base"]) == ("spec", 30, "dev")
    bad = client.post("/personal/tasks", data={"title": "w", "timeout_min": "3"})
    assert bad.status_code == 400
    page = client.get(f"/personal/tasks/{t['id']}").text
    assert 'name="timeout_min"' in page and "update" not in page.lower().replace("updated", "")


def test_logs_have_no_secrets(client, env, hook, on, llm, monkeypatch, caplog):
    monkeypatch.setenv("FIXER_SPEC_LLM_URL", llm.url)
    monkeypatch.setenv("FIXER_SPEC_LLM_KEY", LLM_KEY)
    llm.status = 500
    make(client, title="Quiet")
    with caplog.at_level(logging.DEBUG):
        tachikoma.run_pass()
    assert LLM_KEY not in caplog.text and HOOK_SECRET not in caplog.text


def test_save_section_keeps_records_and_uses_session_file():
    from app import spec_prompt
    save = spec_prompt.save_section()
    assert "Never delete or shorten old records" in save
    assert "logs/sessions/" in save
    assert "under 200 lines" not in save
    assert "Do not add a new `## ` section" in save


def test_fix_task_on_a_claude_branch_pushes_to_that_branch(client, env, hook, on):
    """A task that fixes PR N on its claude/ head branch pushes there: no new branch, no new PR."""
    t = db.create_task("personal", "fix", triage="now", repo="menkinds/fixer", base="claude/feat-9",
                       fix_pr="https://github.com/menkinds/fixer/pull/9")
    tachikoma.run_pass()
    b = hook.calls[0]["body"]
    assert b["thread"] == t["id"] and b["base"] == "claude/feat-9"
    assert b["branch"] == "claude/feat-9" and b["create_pr"] is False


def test_fix_task_on_main_still_opens_a_pr(client, env, hook, on):
    db.create_task("personal", "fix", triage="now", repo="menkinds/fixer", base="main",
                   fix_pr="https://github.com/menkinds/fixer/pull/9")
    tachikoma.run_pass()
    b = hook.calls[0]["body"]
    assert "branch" not in b and b["create_pr"] is True


def test_prompt_task_also_sends_body(client, env, hook, on):
    """A task with its own prompt still sends the body: the prompt may point at a list that lives only there."""
    tid = make(client, prompt="# Task: z\n\n발견 목록은 본문에 있다.", body="- `c9d6a7436e7c` tap-target {\"h\": 38}")
    tachikoma.run_pass()
    sent = hook.calls[0]["body"]["prompt"]
    assert sent.startswith("# Task: z") and "`c9d6a7436e7c` tap-target" in sent
    assert sent.index("c9d6a7436e7c") < sent.index("## Save before you finish")
    again = tachikoma.build_prompt(db.get_task(tid))
    assert again.count("c9d6a7436e7c") == 1  # reused sent_prompt: no second copy


def test_follow_up_sends_body():
    p = spec_prompt.build_follow_up({"title": "t", "repo": "a/b", "body": "목록 A"}, [{"text": "q", "answer": "a"}], "b")
    assert "목록 A" in p
