from app import db
from tests.test_confirm_migration import setup
from tests.test_mcp_dispatch import client, env, hook, make  # noqa: F401


def test_owner_tab_renders_migrated_rows_and_answer_archives(client, env):
    setup(client, env)
    db.run_startup_migrations()
    for url in ("/questions?to=owner", "/questions?to=lucy", "/questions"):
        r = client.get(url)
        assert r.status_code == 200, (url, r.text[:300])
    page = client.get("/questions?to=owner").text
    assert "[확인] 열린 것" in page and "[확인] 끝난 것" not in page
    assert "[확인] 끝난 것" in client.get("/questions?to=owner&view=archive").text
    qid = db.list_owner_questions("open")[0]["id"]
    r = client.post(f"/questions/owner/{qid}/answer", data={"answer": "OK"}, follow_redirects=False)
    assert r.status_code == 303
    assert db.list_owner_questions("open") == []
    assert client.get("/questions?to=owner").status_code == 200
