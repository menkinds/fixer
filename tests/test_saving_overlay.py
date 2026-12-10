from pathlib import Path

from app import db
from tests.test_attachments import client, env  # noqa: F401

T = Path(__file__).resolve().parent.parent / "synology/app/templates"


def test_save_button_has_no_text():
    for name in ("new.html", "task.html"):
        html = (T / name).read_text(encoding="utf-8")
        assert "icon('save') }} 저장" not in html, name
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
