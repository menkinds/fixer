"""Owner avatar upload: upload, override order, reset, bad type, too large, bad agent id, auth."""
import pytest

from app import avatars
from tests.test_oauth import OWNER, client  # noqa: F401

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50
JPG = b"\xff\xd8\xff\xe0" + b"0" * 50
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"0" * 50


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path))
    return tmp_path


def up(c, ident, data, name="a.png", headers=OWNER):
    return c.post(f"/agents/avatar/{ident}", headers=headers, files={"file": (name, data, "image/png")},
                  follow_redirects=False)


def test_upload_override_and_reset(client, data):
    assert avatars.avatar_url("lucy") == "/static/avatars/lucy.png"
    assert avatars.avatar_url("lara") == ""
    assert "data-avatar=\"lara\"" in client.get("/agents", headers=OWNER).text
    assert up(client, "lucy", PNG).status_code == 303
    assert up(client, "lara", JPG, "x.png").status_code == 303  # type comes from the bytes, not the name
    url = avatars.avatar_url("lucy")
    assert url.startswith("/avatars/lucy?v=")  # uploaded first, then the bundled PNG
    r = client.get("/avatars/lucy")
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"
    assert client.get("/avatars/lara").headers["content-type"] == "image/jpeg"
    assert (data / "avatars" / "lara.jpg").is_file()
    assert up(client, "lara", WEBP).status_code == 303  # a new type replaces the old file
    assert [p.name for p in (data / "avatars").glob("lara.*")] == ["lara.webp"]
    assert "/avatars/lucy?v=" in client.get("/agents", headers=OWNER).text
    r = client.post("/agents/avatar/lucy", headers=OWNER, data={"action": "reset"}, follow_redirects=False)
    assert r.status_code == 303
    assert avatars.avatar_url("lucy") == "/static/avatars/lucy.png"
    assert client.get("/avatars/lucy").status_code == 404


def test_bad_type_too_large_empty(client, data):
    r = up(client, "lucy", b"GIF89a" + b"0" * 20, "a.png")
    assert r.status_code == 400 and "PNG, JPG, WEBP" in r.text
    r = up(client, "lucy", b"<svg onload=1>", "a.png")
    assert r.status_code == 400
    r = up(client, "lucy", PNG + b"0" * avatars.MAX_BYTES)
    assert r.status_code == 400 and "너무 큽니다" in r.text
    assert up(client, "lucy", b"").status_code == 400
    assert not list((data / "avatars").glob("*")) if (data / "avatars").exists() else True


@pytest.mark.parametrize("ident", ["..%2Fevil", "Lucy", "a.b", "nobody", "x" * 60, "%2e%2e"])
def test_bad_agent_id(client, data, ident):
    r = up(client, ident, PNG)
    assert r.status_code in (404, 405) and not list(data.rglob("*.png"))
    assert client.get(f"/avatars/{ident}").status_code in (404, 405)


def test_auth_and_origin(client, data):
    assert up(client, "lucy", PNG, headers={}).status_code == 403
    assert up(client, "lucy", PNG, headers={"Cf-Access-Authenticated-User-Email": "other@example.test"}).status_code == 403
    assert up(client, "lucy", PNG, headers={**OWNER, "Origin": "https://evil.example"}).status_code == 403
    assert not (data / "avatars").exists()


def test_avatar_row_markup_phone_layout(client, data):
    import re
    html = client.get("/agents", headers=OWNER).text
    sec = html[html.index('id="avatars"'):]
    rows = re.findall(r'<li data-avatar="([^"]+)">(.*?)</li>', sec, re.S)
    assert rows
    for ident, body in rows:
        m = re.search(r'<input class="avfile" id="([^"]+)" type="file" name="file"[^>]*required[^>]*aria-label=', body)
        assert m, ident
        assert f'<label class="btn btn-outline avpick" for="{m.group(1)}">' in body
        assert "올리기" in body
    css = sec[sec.index("<style>"):sec.index("</style>")]
    assert "white-space:nowrap" in css and "margin-top:0" in css
    assert re.search(r"#avatars \.avpick, #avatars \.avbtn\{margin-top:0[^}]*white-space:nowrap", css)
    assert "text-overflow:ellipsis" in css
