import io
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.app import create_app

ICONS = Path(__file__).resolve().parent.parent / "synology" / "app" / "static" / "icons"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("FIXER_DATA_DIR", str(tmp_path / "d"))
    return TestClient(create_app())


def _png_size(client, url):
    r = client.get(url)
    assert r.status_code == 200
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n"
    return Image.open(io.BytesIO(r.content)).size


def test_manifest(client):
    r = client.get("/static/manifest.webmanifest")
    assert r.status_code == 200
    assert r.headers["content-type"].split(";")[0] in ("application/manifest+json", "application/json")
    m = r.json()
    assert (m["name"], m["theme_color"], m["background_color"]) == ("FIXER", "#2F7DF6", "#2F7DF6")
    got = {(i["sizes"], i["purpose"]) for i in m["icons"]}
    assert got == {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")}
    for i in m["icons"]:
        w, h = i["sizes"].split("x")
        assert _png_size(client, i["src"]) == (int(w), int(h))


@pytest.mark.parametrize("name,size", [("apple-touch-icon", 180), ("favicon-32", 32), ("favicon-48", 48)])
def test_small_icons(client, name, size):
    assert _png_size(client, f"/static/icons/{name}.png") == (size, size)


def test_svg_served_and_colours(client):
    r = client.get("/static/icons/icon.svg")
    assert r.status_code == 200
    assert "#2F7DF6" in r.text and 'id="eyeB"' in r.text
    # PNG is a render of the SVG: corner is the blue field, centre is near-white.
    im = Image.open(ICONS / "icon-512.png").convert("RGB")
    assert im.getpixel((2, 2)) == (0x2F, 0x7D, 0xF6)
    assert min(im.getpixel((256, 256))) > 230


def test_service_worker(client):
    r = client.get("/sw.js")
    assert r.status_code == 200
    assert r.headers["content-type"].split(";")[0] in ("text/javascript", "application/javascript")
    assert "no-cache" in r.headers["cache-control"]
    assert "<html" not in r.text.lower()
    assert "caches" not in r.text and "caches.open" not in r.text


def test_base_head(client):
    t = client.get("/").text
    assert '<link rel="manifest" href="/static/manifest.webmanifest" crossorigin="use-credentials">' in t
    for s in ("icon-192.png", "favicon-48.png", "favicon-32.png"):
        assert f'rel="icon"' in t and f"/static/icons/{s}" in t
    assert 'rel="apple-touch-icon" href="/static/icons/apple-touch-icon.png"' in t
    assert '<meta name="theme-color" content="#2F7DF6">' in t
    assert re.search(r'navigator\.serviceWorker && window\.isSecureContext\) navigator\.serviceWorker\.register\("/sw\.js"\)', t)
