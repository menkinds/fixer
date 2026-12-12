"""Avatar pictures of agents. ONE place: agent id (see flow.canon) -> picture.
Order: a picture the owner uploaded (<data dir>/avatars/<id>.<ext>), then the PNG in static/avatars/, then "".
An agent with neither keeps the robot icon."""
import os
import re
from pathlib import Path

AVATARS = {
    "lucy": "lucy.png", "talia": "talia.png", "kiwi": "kiwi.png", "rebecca": "rebecca.png",
    "bato": "batou.png", "motoko": "motoko.png", "tachikoma": "tachikoma.png", "v": "v.png",
}
MAX_BYTES = 2 * 1024 * 1024
ID_RE = re.compile(r"[a-z0-9_-]{1,30}")
EXTS = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}


def valid_id(ident: str) -> bool:
    return bool(ID_RE.fullmatch(ident or ""))


def upload_dir() -> Path:
    return Path(os.environ.get("FIXER_DATA_DIR") or "/app-data") / "avatars"


def sniff(data: bytes) -> str | None:
    """File extension from the magic bytes (not from the file name), or None for an unsupported type."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def uploaded(ident: str) -> Path | None:
    """The uploaded picture file of an agent id, or None."""
    ident = (ident or "").casefold()
    if not valid_id(ident):
        return None
    for ext in EXTS:
        p = upload_dir() / f"{ident}.{ext}"
        if p.is_file():
            return p
    return None


def save_upload(ident: str, data: bytes) -> str | None:
    """Store the picture. Returns an error text (Korean) or None. Replaces an older picture of any type."""
    if not valid_id(ident):
        return "에이전트 이름이 올바르지 않습니다."
    if not data:
        return "파일을 고르세요."
    if len(data) > MAX_BYTES:
        return "파일이 너무 큽니다. 2MB 이하만 올릴 수 있습니다."
    ext = sniff(data)
    if ext is None:
        return "PNG, JPG, WEBP 그림만 올릴 수 있습니다."
    d = upload_dir()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f".{ident}.tmp"
    tmp.write_bytes(data)
    reset(ident)
    os.replace(tmp, d / f"{ident}.{ext}")
    return None


def reset(ident: str) -> None:
    """Delete the uploaded picture, so the bundled one (or the robot icon) shows again."""
    if valid_id(ident):
        for ext in EXTS:
            (upload_dir() / f"{ident}.{ext}").unlink(missing_ok=True)


def avatar_url(ident: str) -> str:
    """URL of the avatar of an agent id, or "" when the agent has none."""
    key = (ident or "").casefold()
    up = uploaded(key)
    if up:
        return f"/avatars/{key}?v={int(up.stat().st_mtime_ns)}"
    f = AVATARS.get(key)
    return f"/static/avatars/{f}" if f else ""
