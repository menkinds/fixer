"""Avatar pictures in the agent list: mapped agents get an img, others keep the robot icon."""
import re
from pathlib import Path

from app import avatars
from tests.test_mcp_dispatch import client, env, hook  # noqa: F401

DIR = Path(__file__).resolve().parent.parent / "synology/app/static/avatars"


def test_mapping_and_files():
    assert {k: avatars.avatar_url(k) for k in ("lucy", "bato", "v", "tachikoma")} == {
        "lucy": "/static/avatars/lucy.png", "bato": "/static/avatars/batou.png",
        "v": "/static/avatars/v.png", "tachikoma": "/static/avatars/tachikoma.png"}
    assert all((DIR / f).is_file() for f in avatars.AVATARS.values())
    for k in ("lara", "runner", "krista", "pantry", ""):
        assert avatars.avatar_url(k) == ""


def node(html, key):
    m = re.search(r'<g class="node [^"]*" data-node="%s".*?</g></g>' % key, html, re.S)
    return m.group(0)


def test_flow_nodes(client, env):
    html = client.get("/").text
    for key, f in (("talia", "talia.png"), ("kiwi", "kiwi.png"), ("rebecca", "rebecca.png"), ("bato", "batou.png"),
                   ("motoko", "motoko.png"), ("v", "v.png"), ("lucy", "lucy.png"), ("tachi", "tachikoma.png")):
        assert f'href="/static/avatars/{f}"' in node(html, key)
    lara = node(html, "lara")
    assert "<image" not in lara and "<path" in lara  # robot icon stays
    assert 'class="aic"' in node(html, "talia")  # icon kept under the picture as fallback


def test_cards(client, env):
    html = client.get("/").text
    assert re.search(r'<img src="/static/avatars/talia.png" alt="탈리아" loading="lazy"', html)
    card = re.search(r'<article class="gcard[^"]*"[^>]*data-ident="lara".*?</article>', html, re.S)
    assert card and "<img" not in card.group(0)


def test_round_leaders_and_miu(client, env):
    html = client.get("/").text
    for key in ("lucy", "tachi", "hermes", "miu"):
        n = node(html, key)
        assert '<circle class="sq"' in n and '<rect class="sq"' not in n
    assert 'href="/questions?to=muse"' in html
    # Miu sits to the right of Lucy on the same row (desktop SVG)
    cx = lambda k: float(re.search(r'<circle class="sq" cx="([\d.]+)"', node(html, k)).group(1))
    cy = lambda k: float(re.search(r'<circle class="sq" cx="[\d.]+" cy="([\d.]+)"', node(html, k)).group(1))
    assert cx("miu") > cx("lucy") and cy("miu") == cy("lucy")
