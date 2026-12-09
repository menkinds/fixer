"""OAuth connector for /mcp: discovery, dynamic client registration, consent, and token.

Cloudflare Access does the Google login for /oauth/authorize and sets Cf-Access-Authenticated-User-Email.
This module never logs or stores that email, a code, or a raw token.
"""

import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from . import db
from .icons import icon
from .logging_setup import get_logger

log = get_logger("fixer.oauth")
router = APIRouter()

SCOPES = ("read", "write")
READ_TOOLS = ("list_tasks", "get_task", "list_questions", "get_attachment")
TOKEN_DAYS = 90
REQUEST_MINUTES = 10
CODE_MINUTES = 10
DEFAULT_HOSTS = ("claude.ai", "claude.com", "cursor.com", "www.cursor.com", "grok.com")
CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'self'"
EMAIL_HEADER = "Cf-Access-Authenticated-User-Email"

CSS = """:root{--bg:#141413;--panel:#1d1d1b;--panel2:#22221f;--ink:#ecebe6;--mute:#a8a69e;--line2:#34342f;--acc:#e8b25c;--acc-ink:#141413;--link:#e8b25c;--chip:#262624;color-scheme:dark}
@media (prefers-color-scheme: light){:root{--bg:#f6f5f1;--panel:#ffffff;--panel2:#f3f1ec;--ink:#1d1d1b;--mute:#5f5d57;--line2:#d3d0c8;--acc:#8f5714;--acc-ink:#ffffff;--link:#7d4b10;--chip:#ece9e2;color-scheme:light}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 "Pretendard","Noto Sans KR","Malgun Gothic",system-ui,sans-serif}
a{color:var(--link)}
button,input,select{font:inherit;color:inherit}
.brand{font-weight:700;letter-spacing:.18em;font-size:15px;color:var(--ink);text-decoration:none}
.muted{color:var(--mute);font-size:13px}
.stack{display:flex;flex-direction:column;gap:10px}
.inline{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
input,select{background:var(--panel);border:1px solid var(--line2);border-radius:10px;padding:10px 12px;width:100%;min-height:44px}
input[type=checkbox]{width:20px;height:20px;min-height:0;padding:0;accent-color:var(--acc);flex:none}
.check{display:flex;gap:10px;align-items:center;min-height:44px;cursor:pointer}
input:focus,select:focus,button:focus-visible,a:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
button,.btn{border:1px solid var(--line2);background:var(--panel);color:var(--ink);min-height:40px;padding:8px 14px;border-radius:10px;cursor:pointer;text-decoration:none;display:inline-flex;align-items:center;justify-content:center;gap:6px;white-space:nowrap}
.btn:hover{text-decoration:none}
.btn.primary,button.primary{background:var(--acc);color:var(--acc-ink);border-color:var(--acc);font-weight:700}
.flash{background:var(--chip);border-radius:10px;padding:10px 12px;margin:12px 0}
.gate{max-width:40rem;margin:12vh auto;padding:0 20px}
.gate h1{font-size:32px}
.gate .brand{display:inline-block;margin-bottom:12px}
@media (max-width:720px){input,select,button{font-size:16px}button,.primary,a.primary{min-height:44px}}"""


# ---- helpers --------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _expired(value: str) -> bool:
    return datetime.fromisoformat(value) <= _now()


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def base_url(request: Request) -> str:
    fixed = os.environ.get("FIXER_PUBLIC_BASE_URL", "").strip().rstrip("/")
    if fixed:
        return fixed
    h = request.headers
    https = "cf-visitor" in h or h.get("x-forwarded-proto", "").lower() == "https"
    return f"{'https' if https else 'http'}://{h.get('host', 'localhost')}"


def resource_metadata_url(request: Request) -> str:
    return f"{base_url(request)}/.well-known/oauth-protected-resource"


def redirect_hosts() -> set[str]:
    extra = os.environ.get("FIXER_OAUTH_REDIRECT_HOSTS", "")
    return set(DEFAULT_HOSTS) | {x.strip().lower() for x in extra.split(",") if x.strip()}


def valid_redirect_uri(uri) -> bool:
    if not isinstance(uri, str) or not uri or len(uri) > 2000 or "#" in uri:
        return False
    if any(c.isspace() or ord(c) < 32 for c in uri):
        return False
    try:
        parts = urlsplit(uri)
        host = (parts.hostname or "").lower()
        parts.port  # noqa: B018 - raises ValueError on a bad port
    except ValueError:
        return False
    if parts.username or parts.password or not host:
        return False
    if parts.scheme == "https":
        return host in redirect_hosts()
    return parts.scheme == "http" and host in ("localhost", "127.0.0.1")


def client_ip(request: Request) -> str:
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "unknown")


class _Limit:
    def __init__(self, count: int, seconds: int) -> None:
        self.count, self.seconds = count, seconds
        self.hits: dict[str, list[float]] = {}
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            hits = [t for t in self.hits.get(key, []) if now - t < self.seconds]
            ok = len(hits) < self.count
            if ok:
                hits.append(now)
            if hits:
                self.hits[key] = hits
            else:
                self.hits.pop(key, None)
            return ok

    def reset(self) -> None:
        with self.lock:
            self.hits.clear()


REGISTER_LIMIT = _Limit(20, 3600)
TOKEN_LIMIT = _Limit(30, 60)


def _json(data, status: int = 200) -> JSONResponse:
    return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})


def _oauth_error(error: str, description: str = "", status: int = 400) -> JSONResponse:
    body = {"error": error}
    if description:
        body["error_description"] = description
    return _json(body, status)


def _page(body: str, status: int = 200) -> HTMLResponse:
    doc = (
        '<!doctype html><html lang="ko"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">'
        f"<title>FIXER</title><style>{CSS}</style></head><body>{body}</body></html>"
    )
    return HTMLResponse(doc, status_code=status, headers={"Cache-Control": "no-store", "Content-Security-Policy": CSP})


def _message_page(title: str, text: str, status: int) -> HTMLResponse:
    return _page(
        f'<main class="gate"><p class="brand">FIXER</p><h1>{html.escape(title)}</h1>'
        f'<p class="muted">{html.escape(text)}</p></main>', status)


def _result_page(title: str, text: str, href: str) -> HTMLResponse:
    return _page(
        f'<main class="gate"><p class="brand">FIXER</p><h1>{html.escape(title)}</h1>'
        f'<p class="muted">{html.escape(text)}</p>'
        f'<p><a class="btn primary" href="{html.escape(href, quote=True)}">계속</a></p></main>')


def _with_query(uri: str, params: dict[str, str]) -> str:
    sep = "&" if "?" in uri else "?"
    return uri + sep + urlencode(params)


# ---- discovery ------------------------------------------------------------

@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
def protected_resource(request: Request):
    base = base_url(request)
    return _json({
        "resource": f"{base}/mcp",
        "authorization_servers": [base],
        "scopes_supported": list(SCOPES),
        "bearer_methods_supported": ["header"],
    })


@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/oauth-authorization-server/mcp")
def authorization_server(request: Request):
    base = base_url(request)
    return _json({
        "issuer": base,
        "authorization_endpoint": f"{base}/oauth/authorize",
        "token_endpoint": f"{base}/oauth/token",
        "registration_endpoint": f"{base}/oauth/register",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": list(SCOPES),
    })


# ---- registration ---------------------------------------------------------

@router.post("/oauth/register")
async def register(request: Request):
    if not REGISTER_LIMIT.allow(client_ip(request)):
        return _oauth_error("too_many_requests", "try again later", 429)
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return _oauth_error("invalid_client_metadata", "JSON object required")
    uris = body.get("redirect_uris")
    if not isinstance(uris, list) or not uris or len(uris) > 10 or not all(valid_redirect_uri(u) for u in uris):
        return _oauth_error("invalid_redirect_uri", "redirect_uris not allowed")
    name = body.get("client_name")
    name = name.strip()[:100] if isinstance(name, str) and name.strip() else "client"
    client_id = "fxc_" + secrets.token_urlsafe(18)
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO oauth_clients (client_id, client_name, redirect_uris, created_at) VALUES (?, ?, ?, ?)",
            (client_id, name, json.dumps(uris), _iso(_now())))
    log.info("client registered")
    return _json({
        "client_id": client_id, "client_name": name, "redirect_uris": uris,
        "grant_types": ["authorization_code"], "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }, 201)


def _client(client_id) -> dict | None:
    if not isinstance(client_id, str):
        return None
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM oauth_clients WHERE client_id = ?", (client_id,)).fetchone()
    finally:
        conn.close()
    return None if r is None else {"name": r["client_name"], "uris": json.loads(r["redirect_uris"])}


# ---- consent --------------------------------------------------------------

def _email_gate(request: Request) -> HTMLResponse | None:
    """Return a 403 page when the caller is not a signed-in, allowed user. Never use the email elsewhere."""
    email = request.headers.get(EMAIL_HEADER, "").strip().lower()
    if not email:
        return _message_page("먼저 로그인하세요", "Google 로그인(Cloudflare Access) 후에 다시 열어 주세요.", 403)
    allowed = [x.strip().lower() for x in os.environ.get("FIXER_OAUTH_ALLOWED_EMAILS", "").split(",") if x.strip()]
    if allowed and email not in allowed:
        return _message_page("허용되지 않은 계정", "이 계정은 FIXER에 연결할 수 없습니다.", 403)
    return None


def _consent_page(request_id: str, client_name: str) -> HTMLResponse:
    return _page(
        f'<main class="gate"><p class="brand">FIXER</p>'
        f'<h1>{icon("plug")} 연결 요청</h1>'
        f'<p class="muted">{html.escape(client_name)} 앱이 FIXER에 연결하려고 합니다. '
        "이 연결은 소유자 lane(personal, company) 전체를 쓸 수 있습니다.</p>"
        '<p class="flash">소유자만 연결할 수 있습니다.</p>'
        '<form class="stack" method="post" action="/oauth/authorize">'
        f'<input type="hidden" name="request_id" value="{html.escape(request_id, quote=True)}">'
        '<label for="scope">권한</label>'
        '<select id="scope" name="scope">'
        '<option value="write" selected>쓰기: 모든 도구</option>'
        '<option value="read">읽기 전용: list_tasks, get_task</option>'
        "</select>"
        '<div class="inline">'
        '<button class="primary" type="submit" name="decision" value="allow">연결 허용</button>'
        '<button type="submit" name="decision" value="deny">거절</button>'
        "</div></form></main>")


@router.get("/oauth/authorize")
def authorize_get(request: Request):
    q = request.query_params
    if (blocked := _email_gate(request)) is not None:
        return blocked
    client = _client(q.get("client_id"))
    redirect_uri = q.get("redirect_uri", "")
    if client is None or redirect_uri not in client["uris"]:
        return _message_page("잘못된 요청", "client_id 또는 redirect_uri가 맞지 않습니다.", 400)
    challenge = q.get("code_challenge", "")
    if q.get("response_type") != "code" or q.get("code_challenge_method") != "S256" or not (43 <= len(challenge) <= 128):
        return _message_page("잘못된 요청", "response_type=code, PKCE S256이 필요합니다.", 400)
    state = q.get("state")
    request_id = secrets.token_urlsafe(24)
    with db.connect() as conn:
        conn.execute("DELETE FROM oauth_requests WHERE expires_at <= ?", (_iso(_now()),))
        conn.execute(
            "INSERT INTO oauth_requests (id, client_id, redirect_uri, state, code_challenge, expires_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (request_id, q["client_id"], redirect_uri, state, challenge,
             _iso(_now() + timedelta(minutes=REQUEST_MINUTES))))
    return _consent_page(request_id, client["name"])


@router.post("/oauth/authorize")
async def authorize_post(request: Request):
    if (blocked := _email_gate(request)) is not None:
        return blocked
    form = await request.form()
    request_id, decision, scope = form.get("request_id"), form.get("decision"), form.get("scope")
    if not isinstance(request_id, str) or decision not in ("allow", "deny") or scope not in SCOPES:
        return _message_page("잘못된 요청", "요청을 다시 시작하세요.", 400)
    with db.immediate() as conn:
        r = conn.execute("SELECT * FROM oauth_requests WHERE id = ?", (request_id,)).fetchone()
        if r is not None:
            conn.execute("DELETE FROM oauth_requests WHERE id = ?", (request_id,))  # one use
    if r is None or _expired(r["expires_at"]):
        return _message_page("요청이 만료됨", "처음부터 다시 연결하세요.", 400)
    state = {"state": r["state"]} if r["state"] else {}
    if decision == "deny":
        return _result_page("연결을 거절했습니다", "토큰은 발급되지 않았습니다.",
                            _with_query(r["redirect_uri"], {"error": "access_denied", **state}))
    code = secrets.token_urlsafe(32)
    with db.connect() as conn:
        conn.execute("DELETE FROM oauth_codes WHERE expires_at <= ?", (_iso(_now()),))
        conn.execute(
            "INSERT INTO oauth_codes (code_hash, client_id, redirect_uri, code_challenge, scope, expires_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (sha256(code), r["client_id"], r["redirect_uri"], r["code_challenge"], scope,
             _iso(_now() + timedelta(minutes=CODE_MINUTES))))
    return _result_page("연결을 허용했습니다", "아래 링크로 앱에 돌아가세요.",
                        _with_query(r["redirect_uri"], {"code": code, **state}))


# ---- token ----------------------------------------------------------------

def _pkce_ok(verifier: str, challenge: str) -> bool:
    digest = hashlib.sha256(verifier.encode()).digest()
    expected = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return hmac.compare_digest(expected.encode(), challenge.encode())


@router.post("/oauth/token")
async def token(request: Request):
    if not TOKEN_LIMIT.allow(client_ip(request)):
        return _oauth_error("too_many_requests", "try again later", 429)
    try:
        form = await request.form()
    except Exception:
        return _oauth_error("invalid_grant")
    f = {k: form.get(k) for k in ("grant_type", "code", "code_verifier", "client_id", "redirect_uri")}
    if f["grant_type"] != "authorization_code" or not all(isinstance(v, str) and v for v in f.values()):
        return _oauth_error("invalid_grant")
    raw = "fxo_" + secrets.token_urlsafe(32)
    with db.immediate() as conn:
        r = conn.execute("SELECT * FROM oauth_codes WHERE code_hash = ?", (sha256(f["code"]),)).fetchone()
        if r is None or r["used_at"]:
            return _oauth_error("invalid_grant")
        conn.execute("UPDATE oauth_codes SET used_at = ? WHERE code_hash = ?", (_iso(_now()), r["code_hash"]))
        if (_expired(r["expires_at"]) or r["client_id"] != f["client_id"] or r["redirect_uri"] != f["redirect_uri"]
                or not _pkce_ok(f["code_verifier"], r["code_challenge"])):
            return _oauth_error("invalid_grant")
        client = conn.execute("SELECT client_name FROM oauth_clients WHERE client_id = ?", (r["client_id"],)).fetchone()
        now = _now()
        conn.execute(
            "INSERT INTO oauth_tokens (token_hash, client_id, client_name, scope, created_at, expires_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (sha256(raw), r["client_id"], client["client_name"] if client else "client", r["scope"], _iso(now),
             _iso(now + timedelta(days=TOKEN_DAYS))))
    log.info("token issued")
    return _json({"access_token": raw, "token_type": "Bearer", "expires_in": TOKEN_DAYS * 86400, "scope": r["scope"]})


# ---- bearer check (used by auth.py) ----------------------------------------

def lookup_token(raw: str) -> str | None:
    """Return the scope of a valid OAuth access token, else None. Touch last_used_at."""
    if not raw.startswith("fxo_"):
        return None
    digest = sha256(raw)
    conn = db.connect()
    try:
        r = conn.execute("SELECT * FROM oauth_tokens WHERE token_hash = ?", (digest,)).fetchone()
        if r is None or not hmac.compare_digest(r["token_hash"].encode(), digest.encode()):
            return None
        if r["revoked_at"] or _expired(r["expires_at"]):
            return None
        conn.execute("UPDATE oauth_tokens SET last_used_at = ? WHERE id = ?", (_iso(_now()), r["id"]))
        conn.commit()
        return r["scope"]
    finally:
        conn.close()


def list_tokens() -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, client_name, scope, created_at, last_used_at, revoked_at FROM oauth_tokens ORDER BY id").fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def revoke_token(token_id: int) -> bool:
    with db.connect() as conn:
        cur = conn.execute(
            "UPDATE oauth_tokens SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL", (_iso(_now()), token_id))
        return cur.rowcount > 0
