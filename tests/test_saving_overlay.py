from pathlib import Path

from app import db
from tests.test_attachments import client, env  # noqa: F401

T = Path(__file__).resolve().parent.parent / "synology/app/templates"


def test_save_button_has_text():
    for name in ("new.html", "task.html"):
        html = (T / name).read_text(encoding="utf-8")
        assert "icon('save') }} 저장</button>" in html, name
        assert 'aria-label="저장"' in html, name
        assert "data-saving" in html, name


def test_pages_render_saving_overlay(client):
    html = client.get("/personal/new").text
    assert 'id="saving"' in html and "저장 중" in html and "<form" in html and "data-saving" in html


def test_create_and_edit_go_to_inbox(client):
    r = client.post("/personal/tasks", data={"title": "inbox go"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/personal"
    tid = [t for t in db.list_tasks("personal") if t["title"] == "inbox go"][0]["id"]
    r = client.post(f"/personal/tasks/{tid}", data={"title": "inbox go 2"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/personal"
    assert db.get_task(tid)["title"] == "inbox go 2"


def test_saving_overlay_is_not_bright(client):
    html = client.get("/").text
    assert "rgba(255,255,255" not in html.split(".saving{")[1].split("}")[0]
    assert "var(--bg) 35%" in html


def test_one_save_button_at_top_right():
    for name in ("new.html", "task.html"):
        html = (T / name).read_text(encoding="utf-8")
        head = html.split('<div class="pagehead">')[1].split("</div>")[0]
        assert 'aria-label="저장"' in head and 'form="' in head, name
        assert html.count('aria-label="저장"') == 1, name


def test_edit_saves_priority_with_the_same_form(client):
    r = client.post("/personal/tasks", data={"title": "pri one"}, follow_redirects=False)
    tid = [t for t in db.list_tasks("personal") if t["title"] == "pri one"][0]["id"]
    html = client.get(f"/personal/tasks/{tid}").text
    assert 'id="edittask"' in html and 'form="edittask"' in html and 'name="priority"' in html
    assert "/priority" not in html
    r = client.post(f"/personal/tasks/{tid}", data={"title": "pri one", "priority": "top"}, follow_redirects=False)
    assert r.status_code == 303 and db.get_task(tid)["priority"] == "top"
    assert client.post(f"/personal/tasks/{tid}", data={"title": "pri one", "priority": "zzz"}).status_code == 400
