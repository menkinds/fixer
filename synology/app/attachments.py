"""Image attachments on tasks.

Files live in {FIXER_DATA_DIR}/attachments/<task_id>/<attachment id><suffix>.
The original filename stays in the database only. The type comes from the magic bytes.

Signed download URL: GET /api/attachments/<id>?exp=<unix seconds>&sig=<hex>
  sig = hex( HMAC-SHA256( key, "<id>.<exp>" ) )
The key is FIXER_ATTACHMENT_SIGN_SECRET, or a random key file {FIXER_DATA_DIR}/attachment_sign.key.
"""

import base64
import binascii
import hashlib
import hmac
import os
import re
import secrets
import shutil
import time
import uuid
from pathlib import Path

from . import db, settings_store
from .config import DEFAULTS
from .logging_setup import get_logger

log = get_logger("fixer.attachments")

MAX_BYTES_DEFAULT = 10485760
MAX_COUNT_DEFAULT = 10
TTL_DEFAULT = 86400
FALLBACK_BASE = "https://fixer.effortlesslab.com"
SUFFIX = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}
_EXT_MIME = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp",
             "gif": "image/gif"}
_ID = re.compile(r"^[0-9a-f]{32}$")
FIELDS = ("id", "task_id", "filename", "mime", "size", "sha256", "created_at")


class AttachmentError(db.TaskError):
    """A rule violation. `code` is an HTTP status."""


def _int_env(key: str, default: int) -> int:
    raw = settings_store.get(key).strip()
    try:
        val = int(raw) if raw else default
    except ValueError:
        return default
    return val if val > 0 else default


def max_bytes() -> int:
    return _int_env("FIXER_ATTACHMENT_MAX_BYTES", MAX_BYTES_DEFAULT)


def max_count() -> int:
    return _int_env("FIXER_ATTACHMENT_MAX_COUNT", MAX_COUNT_DEFAULT)


def ttl() -> int:
    return _int_env("FIXER_ATTACHMENT_TTL_SECONDS", TTL_DEFAULT)


def data_dir() -> Path:
    return Path(os.environ.get("FIXER_DATA_DIR") or DEFAULTS["FIXER_DATA_DIR"])


def detect_mime(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def clean_filename(name) -> str:
    name = str(name or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    return name[:200] or "image"


def validate(filename, data, existing: int = 0, pending: int = 0) -> tuple[str, str]:
    """Check one file. Return (clean filename, mime). Raise AttachmentError. No side effect."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise AttachmentError("file is empty", 400)
    if len(data) > max_bytes():
        raise AttachmentError(f"file is too large (max {max_bytes()} bytes)", 413)
    if existing + pending >= max_count():
        raise AttachmentError(f"too many attachments (max {max_count()})", 400)
    name = clean_filename(filename)
    mime = detect_mime(bytes(data[:16]))
    if mime is None:
        raise AttachmentError("file must be a JPEG, PNG, WEBP, or GIF image", 415)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext and _EXT_MIME.get(ext) != mime:
        raise AttachmentError("file extension does not match the image content", 415)
    return name, mime


def decode_b64(text) -> bytes:
    if not isinstance(text, str):
        raise AttachmentError("data must be base64 text", 400)
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise AttachmentError("data is not valid base64", 400)


def _task_dir(task_id: str) -> Path:
    if not _ID.match(task_id):
        raise AttachmentError("bad task id", 400)
    return data_dir() / "attachments" / task_id


def count(task_id: str) -> int:
    conn = db.connect()
    try:
        return conn.execute("SELECT COUNT(*) FROM attachments WHERE task_id = ?", (task_id,)).fetchone()[0]
    finally:
        conn.close()


def validate_many(task_id: str | None, items: list[tuple[str, bytes]]) -> list[tuple[str, str, bytes]]:
    """Validate every file before any write. Return (filename, mime, bytes) triples."""
    existing = count(task_id) if task_id else 0
    out = []
    for i, (name, data) in enumerate(items):
        clean, mime = validate(name, data, existing, i)
        out.append((clean, mime, bytes(data)))
    return out


def store(task_id: str, checked: list[tuple[str, str, bytes]]) -> list[dict]:
    """Write validated files. All or nothing: on a failure, remove what this call wrote."""
    folder = _task_dir(task_id)
    written: list[Path] = []
    ids: list[str] = []
    try:
        folder.mkdir(parents=True, exist_ok=True)
        conn = db.connect()
        try:
            with conn:
                for name, mime, data in checked:
                    att_id = uuid.uuid4().hex
                    path = folder / (att_id + SUFFIX[mime])
                    path.write_bytes(data)
                    written.append(path)
                    conn.execute(
                        "INSERT INTO attachments (id, task_id, filename, mime, size, sha256, created_at)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (att_id, task_id, name, mime, len(data), hashlib.sha256(data).hexdigest(), db._now()))
                    ids.append(att_id)
        finally:
            conn.close()
    except Exception as e:
        for p in written:
            p.unlink(missing_ok=True)
        _rmdir_if_empty(folder)
        if isinstance(e, AttachmentError):
            raise
        log.warning("attachment store failed (%s)", type(e).__name__)
        raise AttachmentError("could not store the file", 500)
    return [get(i) for i in ids]  # type: ignore[misc]


def add_many(task_id: str, items: list[tuple[str, bytes]]) -> list[dict]:
    return store(task_id, validate_many(task_id, items))


def get(att_id: str) -> dict | None:
    if not isinstance(att_id, str) or not _ID.match(att_id):
        return None
    conn = db.connect()
    try:
        r = conn.execute(f"SELECT {', '.join(FIELDS)} FROM attachments WHERE id = ?", (att_id,)).fetchone()
    finally:
        conn.close()
    return dict(r) if r else None


def list_for_task(task_id: str) -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute(f"SELECT {', '.join(FIELDS)} FROM attachments WHERE task_id = ?"
                            " ORDER BY created_at, rowid", (task_id,)).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def path_of(att: dict) -> Path:
    return _task_dir(att["task_id"]) / (att["id"] + SUFFIX[att["mime"]])


def read_bytes(att: dict) -> bytes | None:
    try:
        return path_of(att).read_bytes()
    except OSError:
        return None


def _rmdir_if_empty(folder: Path) -> None:
    try:
        folder.rmdir()  # only works on an empty directory
    except OSError:
        pass


def delete(task_id: str, att_id: str) -> None:
    """Remove the row and the file. Raise AttachmentError (404) when the id is not on this task."""
    att = get(att_id)
    if att is None or att["task_id"] != task_id:
        raise AttachmentError("attachment not found", 404)
    conn = db.connect()
    try:
        with conn:
            conn.execute("DELETE FROM attachments WHERE id = ?", (att_id,))
    finally:
        conn.close()
    path_of(att).unlink(missing_ok=True)
    _rmdir_if_empty(_task_dir(task_id))


def discard_task(task_id: str) -> None:
    """Remove a task that was just created, with its files. Used when a create must roll back."""
    conn = db.connect()
    try:
        with conn:
            conn.execute("DELETE FROM attachments WHERE task_id = ?", (task_id,))
            conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    finally:
        conn.close()
    shutil.rmtree(_task_dir(task_id), ignore_errors=True)


# ---- signed URLs ----

def _key() -> bytes:
    env = os.environ.get("FIXER_ATTACHMENT_SIGN_SECRET", "")
    if env:
        return env.encode()
    path = data_dir() / "attachment_sign.key"
    try:
        found = path.read_bytes().strip()
        if found:
            return found
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = secrets.token_hex(32).encode()
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(fresh)
        return fresh
    except FileExistsError:  # another worker won the race
        return path.read_bytes().strip()


def _sig(att_id: str, exp: int) -> str:
    return hmac.new(_key(), f"{att_id}.{exp}".encode(), hashlib.sha256).hexdigest()


def sign(att_id: str, now: float | None = None) -> tuple[int, str]:
    exp = int((time.time() if now is None else now) + ttl())
    return exp, _sig(att_id, exp)


def verify(att_id: str, exp, sig) -> bool:
    if not isinstance(exp, str) or not isinstance(sig, str) or not exp.isdigit() or not sig:
        return False
    if int(exp) < time.time():
        return False
    return hmac.compare_digest(_sig(att_id, int(exp)).encode(), sig.encode())


def base_url() -> str:
    return (settings_store.get("FIXER_PUBLIC_BASE_URL").strip().rstrip("/")) or FALLBACK_BASE


def signed_url(att_id: str) -> str:
    exp, sig = sign(att_id)
    return f"{base_url()}/api/attachments/{att_id}?exp={exp}&sig={sig}"


def with_urls(task_id: str) -> list[dict]:
    """Attachment metadata with a fresh signed URL. No file bytes."""
    return [{k: v for k, v in a.items() if k != "task_id"} | {"url": signed_url(a["id"])}
            for a in list_for_task(task_id)]


# ---- prompt section ----

HEADING = "## 참고 이미지"
_SECTION = re.compile(r"(?:\n|^)## 참고 이미지\b.*?(?=\n## |\Z)", re.S)


def strip_section(prompt: str) -> str:
    return _SECTION.sub("", prompt).rstrip()


INLINE_DEFAULT = 61440  # 60 KiB raw -> about 82 KB of base64, so the whole prompt stays under 100 KB
_SHRINK_STEPS = ((1280, 80), (1024, 70), (800, 60), (640, 50))  # (max long side px, JPEG quality)
_KEEP_BELOW = 20480  # small files are sent as they are


def shrink_image(data: bytes, mime: str, limit: int) -> tuple[bytes, str] | None:
    """Return (bytes, mime) of at most `limit` bytes, or None when the image cannot be made that small.

    Small files stay as they are. Bigger ones are resized and re-encoded as JPEG (needs Pillow;
    without it only a file that already fits is returned). GIF is never re-encoded (it may be animated).
    """
    if len(data) <= min(limit, _KEEP_BELOW) or mime == "image/gif":
        return (data, mime) if len(data) <= limit else None
    best: tuple[bytes, str] | None = (data, mime) if len(data) <= limit else None
    try:
        import io

        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(data)) as im0:
            im0 = ImageOps.exif_transpose(im0)
            if im0.mode in ("RGBA", "LA", "P"):
                im0 = im0.convert("RGBA")
                bg = Image.new("RGB", im0.size, "white")
                bg.paste(im0, mask=im0.split()[-1])
                im0 = bg
            elif im0.mode != "RGB":
                im0 = im0.convert("RGB")
            for side, quality in _SHRINK_STEPS:
                im = im0.copy()
                im.thumbnail((side, side))
                out = io.BytesIO()
                im.save(out, "JPEG", quality=quality, optimize=True)
                if len(out.getvalue()) <= limit:
                    return out.getvalue(), "image/jpeg"
    except Exception as e:  # noqa: BLE001 - a bad image must not stop the send
        log.info("image re-encode skipped (%s)", type(e).__name__)
    return best


def inline_budget() -> int:
    """Total raw bytes of images sent as base64 in one prompt. 0 turns inline off."""
    raw = settings_store.get("FIXER_ATTACHMENT_INLINE_MAX_BYTES").strip()
    try:
        return max(0, int(raw)) if raw else INLINE_DEFAULT
    except ValueError:
        return INLINE_DEFAULT


def prompt_section(task_id: str, inline: bool = False) -> str:
    """The image section for the outgoing prompt. Empty text when the task has no image.

    inline=True puts the image bytes in the text as base64 (the signed URL sits behind
    Cloudflare Access and can answer 302). Images over the budget stay as URLs.
    """
    items = with_urls(task_id)
    if not items:
        return ""
    embedded: list[tuple[dict, str]] = []
    if inline:
        left = inline_budget()
        for a in items:
            data = read_bytes({**a, "task_id": task_id})
            if data is None:
                continue
            small = shrink_image(data, a["mime"], left)
            if small is None:
                continue
            data, mime = small
            left -= len(data)
            embedded.append(({**a, "mime": mime}, base64.b64encode(data).decode()))
    done = {a["id"] for a, _ in embedded}
    rest = [a for a in items if a["id"] not in done]
    folder = f"/tmp/fixer-refs/{task_id}/"
    lines = [HEADING, ""]
    if embedded:
        lines += [f"Reference images for this task. Each image is below as base64. "
                  f"Decode each one into `{folder}` with `base64 -d`, then view it and use it as a visual reference. "
                  "Never commit the image or the temporary folder.", ""]
        for n, (a, b64) in enumerate(embedded, 1):
            lines += [f"### image {n}: {a['filename']} ({a['mime']})", "```base64", b64, "```", ""]
    if rest:
        lines += ["Reference images for this task. Download each file with `curl` into a temporary folder "
                  f"outside the repository, for example `{folder}`. "
                  "View each image and use it as a visual reference. "
                  "Never commit the image, the temporary folder, or the signed URL.", ""]
        lines += [f"- {a['filename']}: {a['url']}" for a in rest]
        if inline:
            lines += ["", "Note: the image above was too large to put in this prompt, so it is not inline. "
                          "Use the link, or continue without it."]
    return "\n".join(lines).rstrip()


def refresh_prompt(prompt: str, task_id: str, inline: bool = False) -> str:
    """Drop any old image section and add a newly signed one when the task has images."""
    base = strip_section(prompt)
    section = prompt_section(task_id, inline)
    return f"{base}\n\n{section}\n" if section else base + ("\n" if prompt.endswith("\n") else "")
