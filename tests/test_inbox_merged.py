import re

from app import db
from tests.test_mcp_dispatch import client, env, hook  # noqa: F401


def _cards(html):
    return re.findall(r'class="card"[^>]*><a href="/(personal|company)/tasks/', html)


def test_merged_inbox_and_lane_select(client):
    db.create_task("personal", "P-ONE", "", "", None, "", "", "")
    db.create_task("company", "C-ONE", "", "", None, "", "", "")
    both = client.get("/inbox").text
    assert "P-ONE" in both and "C-ONE" in both
    assert sorted(_cards(both)) == ["company", "personal"]
    assert 'href="/inbox?l=personal"' in both and 'href="/inbox?l=company"' in both
    pers = client.get("/inbox?l=personal").text
    assert "P-ONE" in pers and "C-ONE" not in pers
    comp = client.get("/inbox?l=company").text
    assert "C-ONE" in comp and "P-ONE" not in comp
    assert "P-ONE" in client.get("/inbox?l=bogus").text  # unknown lane = merged


def test_header_has_one_inbox_link(client):
    html = client.get("/questions").text
    head = html[html.index("<header"):html.index("</header>")]
    assert 'href="/inbox"' in head
    assert 'href="/personal"' not in head and 'href="/company"' not in head


def test_trouble_section_below_active(client):
    a = db.create_task("personal", "T-ACTIVE", "", "", None, "", "", "")
    e = db.create_task("personal", "T-ESC", "", "", None, "", "", "")
    f = db.create_task("company", "T-FAIL", "", "", None, "", "", "")
    d = db.create_task("personal", "T-DONE", "", "", None, "", "", "")
    for t, st in ((a, "running"), (e, "escalated"), (f, "failed"), (d, "done")):
        conn = db.connect()
        with conn:
            conn.execute("UPDATE tasks SET status = ? WHERE id = ?", (st, t["id"]))
        conn.close()
    html = client.get("/inbox").text
    sec = lambda k: html[html.index(f'id="sec-{k}"'):].split("</details>")[0]
    assert "T-ESC" in sec("trouble") and "T-FAIL" in sec("trouble")
    assert "T-ESC" not in sec("finished") and "T-FAIL" not in sec("finished")
    assert "T-DONE" in sec("finished")
    assert html.index('id="sec-active"') < html.index('id="sec-trouble"') < html.index('id="sec-finished"')


def _set(t, st):
    conn = db.connect()
    with conn:
        conn.execute("UPDATE tasks SET status = ? WHERE id = ?", (st, t["id"]))


def test_first_nonempty_work_section_open_and_summary(client):
    r = db.create_task("personal", "S-RUN", "", "", None, "", "", "")
    h = db.create_task("personal", "S-HELD", "", "", None, "", "", "")
    d = db.create_task("personal", "S-DONE", "", "", None, "", "", "")
    _set(r, "running"); _set(h, "held"); _set(d, "done")
    html = client.get("/inbox").text
    assert re.search(r'<details class="sec" id="sec-active" open>', html)
    assert not re.search(r'id="sec-(held|finished)" open', html)
    assert 'aria-label="진행중 1"' in html and 'aria-label="보류 1"' in html
    assert 'aria-label="완료·종료 1"' in html and 'aria-label="상위 전달·실패 0"' in html
    assert 'title="진행중"' in html and not re.search(r'진행중 <b>', html)
    assert 'href="#sec-held"' in html


def test_company_inbox_summary_has_no_personal(client):
    p = db.create_task("personal", "S-PERS", "", "", None, "", "", "")
    db.create_task("company", "S-COMP", "", "", None, "", "", "")
    _set(p, "held")
    html = client.get("/inbox?l=company").text
    assert "S-PERS" not in html and 'aria-label="보류 0"' in html


def test_section_paging_100(client):
    for i in range(101):
        db.create_task("personal", f"PG-{i}", "", "", None, "", "", "")
    html = client.get("/inbox").text
    assert "인박스 (101)" in html and len(_cards(html)) == 100
    assert len(_cards(client.get("/inbox?page_inbox=2").text)) == 1
