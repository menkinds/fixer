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
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from . import agents, db, settings_store
from .icons import icon
from .logging_setup import get_logger

log = get_logger("fixer.oauth")
router = APIRouter()

SCOPES = ("read", "write")
READ_TOOLS = ("list_tasks", "get_task", "list_questions", "get_attachment")
ACCESS_HOURS = 24
REFRESH_DAYS = 90
AGENT_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{1,29}$")
REQUEST_MINUTES = 10
CODE_MINUTES = 10
DEFAULT_HOSTS = ("claude.ai", "claude.com", "cursor.com", "www.cursor.com", "grok.com")
CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'self'"
EMAIL_HEADER = "Cf-Access-Authenticated-User-Email"

CSS = """:root{--bg:#141413;--panel:#1d1d1b;--panel2:#22221f;--ink:#ecebe6;--mute:#a8a69e;--line2:#34342f;--acc:#e8b25c;--acc-ink:#141413;--link:#e8b25c;--chip:#262624;color-scheme:dark}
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
    fixed = settings_store.get("FIXER_PUBLIC_BASE_URL").strip().rstrip("/")
    if fixed:
        return fixed
    h = request.headers
    https = "cf-visitor" in h or h.get("x-forwarded-proto", "").lower() == "https"
    return f"{'https' if https else 'http'}://{h.get('host', 'localhost')}"


def resource_metadata_url(request: Request) -> str:
    return f"{base_url(request)}/.well-known/oauth-protected-resource"


def redirect_hosts() -> set[str]:
    extra = settings_store.get("FIXER_OAUTH_REDIRECT_HOSTS")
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
        "revocation_endpoint": f"{base}/oauth/revoke",
        "grant_types_supported": ["authorization_code", "refresh_token"],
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
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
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

def owner_emails() -> list[str]:
    return [x.strip().lower() for x in os.environ.get("FIXER_OAUTH_ALLOWED_EMAILS", "").split(",") if x.strip()]


def owner_gate(request: Request) -> HTMLResponse | None:
    """Return a 403 page unless the caller is the FIXER owner: signed in through Access AND listed in
    FIXER_OAUTH_ALLOWED_EMAILS. An empty list approves nobody. Never use the email elsewhere."""
    email = request.headers.get(EMAIL_HEADER, "").strip().lower()
    if not email:
        back = request.url.path if request.url.path.startswith("/") else "/"
        return _page(
            '<main class="gate"><p class="brand">FIXER</p><h1>먼저 로그인하세요</h1>'
            '<p class="muted">관리자 화면은 로그인한 소유자만 열 수 있습니다. '
            f'로그인하면 이 화면({html.escape(back)})으로 돌아옵니다.</p>'
            f'<p class="inline"><a class="btn primary" href="{html.escape(back, quote=True)}">로그인</a>'
            '<a class="btn" href="/">홈으로</a></p></main>', 403)
    owners = owner_emails()
    if not owners:
        return _message_page("소유자 설정 필요", "FIXER_OAUTH_ALLOWED_EMAILS에 소유자 이메일이 없어 아무도 승인할 수 없습니다.", 403)
    if email not in owners:
        return _message_page("소유자만 가능", "이 계정은 FIXER 에이전트를 승인할 수 없습니다.", 403)
    return None


def same_origin(request: Request) -> bool:
    """A form POST from another site is refused. A missing Origin header (old clients) is allowed."""
    origin = request.headers.get("origin")
    if not origin:
        return True
    host = request.headers.get("host", "")
    return urlsplit(origin).netloc == host or origin.rstrip("/") == base_url(request)


def _consent_page(request_id: str, client_name: str) -> HTMLResponse:
    role_opts = "".join(
        f'<option value="{html.escape(a.name, quote=True)}"{" selected" if a.name == "hermes" else ""}>'
        f"{html.escape(a.name)} · {'모든 도구' if a.tools is None else str(len(a.tools)) + '개 도구'}</option>"
        for a in agents.AGENTS)
    name_opts = "".join(f'<option value="{html.escape(a.name, quote=True)}">' for a in agents.AGENTS)
    return _page(
        f'<main class="gate"><p class="brand">FIXER</p>'
        f'<h1>{icon("plug")} 연결 요청</h1>'
        f'<p class="muted">{html.escape(client_name)} 앱이 FIXER에 연결하려고 합니다. '
        "아래에서 이 에이전트의 이름, 역할, 쓸 수 있는 lane을 정하세요.</p>"
        '<p class="flash">소유자만 승인할 수 있습니다.</p>'
        '<form class="stack" method="post" action="/oauth/authorize">'
        f'<input type="hidden" name="request_id" value="{html.escape(request_id, quote=True)}">'
        '<label for="agent">에이전트 이름 (소문자·숫자·-_, 2~30자)</label>'
        '<input id="agent" name="agent" list="agent-names" required maxlength="30" autocomplete="off" '
        'placeholder="lucy, muse, hermes 또는 새 이름">'
        f'<datalist id="agent-names">{name_opts}</datalist>'
        '<label for="role">역할 (쓸 수 있는 도구)</label>'
        f'<select id="role" name="role">{role_opts}</select>'
        '<p class="muted">lucy·muse·hermes처럼 이미 있는 이름은 같은 이름의 역할만 고를 수 있습니다.</p>'
        '<span>lane</span>'
        '<label class="check"><input type="checkbox" name="lane" value="personal" checked> personal</label>'
        '<label class="check"><input type="checkbox" name="lane" value="company"> company (직접 체크해야 열림)</label>'
        '<label for="scope">권한</label>'
        '<select id="scope" name="scope">'
        '<option value="write" selected>쓰기: 역할이 허용한 모든 도구</option>'
        '<option value="read">읽기 전용: list_tasks, get_task, list_questions, get_attachment</option>'
        "</select>"
        '<div class="inline">'
        '<button class="primary" type="submit" name="decision" value="allow">연결 허용</button>'
        '<button type="submit" name="decision" value="deny">거절</button>'
        "</div></form></main>")


def parse_grant(form) -> tuple[str, str, tuple[str, ...]] | str:
    """Return (agent, role, lanes) from the consent form, or an error text."""
    name = form.get("agent")
    name = name.strip().lower() if isinstance(name, str) else ""
    role = form.get("role")
    if not AGENT_NAME_RE.match(name):
        return "에이전트 이름은 소문자로 시작하는 2~30자(소문자·숫자·-_)여야 합니다."
    if name in agents.RESERVED:
        return "이 이름은 FIXER가 이미 쓰고 있습니다."
    if role not in agents.BY_NAME:
        return "역할을 목록에서 고르세요."
    if name in agents.BY_NAME and role != name:
        return f"{name} 이름은 {name} 역할로만 연결할 수 있습니다."
    picked = set(form.getlist("lane")) if hasattr(form, "getlist") else set()
    if not picked or not picked <= set(db.LANES):
        return "lane을 하나 이상 고르세요."
    return name, role, tuple(l for l in db.LANES if l in picked)


@router.get("/oauth/authorize")
def authorize_get(request: Request):
    q = request.query_params
    if (blocked := owner_gate(request)) is not None:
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
    if (blocked := owner_gate(request)) is not None:
        return blocked
    if not same_origin(request):
        return _message_page("잘못된 요청", "다른 사이트에서 보낸 요청입니다.", 403)
    form = await request.form()
    request_id, decision, scope = form.get("request_id"), form.get("decision"), form.get("scope")
    if not isinstance(request_id, str) or decision not in ("allow", "deny") or scope not in SCOPES:
        return _message_page("잘못된 요청", "요청을 다시 시작하세요.", 400)
    grant = parse_grant(form) if decision == "allow" else None
    if isinstance(grant, str):  # a bad choice: keep the request so the owner can fix it
        with db.connect() as conn:
            r = conn.execute("SELECT * FROM oauth_requests WHERE id = ?", (request_id,)).fetchone()
        if r is None or _expired(r["expires_at"]):
            return _message_page("요청이 만료됨", "처음부터 다시 연결하세요.", 400)
        return _message_page("선택을 확인하세요", grant + " 뒤로 가서 다시 고르세요.", 400)
    with db.immediate() as conn:
        r = conn.execute("SELECT * FROM oauth_requests WHERE id = ?", (request_id,)).fetchone()
        if r is not None:
            conn.execute("DELETE FROM oauth_requests WHERE id = ?", (request_id,))  # one use
    if r is None or _expired(r["expires_at"]):
        return _message_page("요청이 만료됨", "처음부터 다시 연결하세요.", 400)
    state = {"state": r["state"]} if r["state"] else {}
    if grant is None:
        return _result_page("연결을 거절했습니다", "토큰은 발급되지 않았습니다.",
                            _with_query(r["redirect_uri"], {"error": "access_denied", **state}))
    agent, role, lanes = grant
    code = secrets.token_urlsafe(32)
    with db.connect() as conn:
        conn.execute("DELETE FROM oauth_codes WHERE expires_at <= ?", (_iso(_now()),))
        conn.execute(
            "INSERT INTO oauth_codes (code_hash, client_id, redirect_uri, code_challenge, scope, expires_at,"
            " agent, role, lanes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (sha256(code), r["client_id"], r["redirect_uri"], r["code_challenge"], scope,
             _iso(_now() + timedelta(minutes=CODE_MINUTES)), agent, role, ",".join(lanes)))
    log.info("consent approved")
    return _result_page("연결을 허용했습니다", "아래 링크로 앱에 돌아가세요.",
                        _with_query(r["redirect_uri"], {"code": code, **state}))


# ---- token ----------------------------------------------------------------

def _pkce_ok(verifier: str, challenge: str) -> bool:
    digest = hashlib.sha256(verifier.encode()).digest()
    expected = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return hmac.compare_digest(expected.encode(), challenge.encode())


def _new_pair() -> tuple[str, str]:
    return "fxo_" + secrets.token_urlsafe(32), "fxr_" + secrets.token_urlsafe(32)


def _token_body(access: str, refresh: str, scope: str) -> JSONResponse:
    return _json({"access_token": access, "token_type": "Bearer", "expires_in": ACCESS_HOURS * 3600,
                  "refresh_token": refresh, "scope": scope})


@router.post("/oauth/token")
async def token(request: Request):
    if not TOKEN_LIMIT.allow(client_ip(request)):
        return _oauth_error("too_many_requests", "try again later", 429)
    try:
        form = await request.form()
    except Exception:
        return _oauth_error("invalid_grant")
    grant_type = form.get("grant_type")
    if grant_type == "refresh_token":
        return _refresh(form)
    f = {k: form.get(k) for k in ("grant_type", "code", "code_verifier", "client_id", "redirect_uri")}
    if grant_type != "authorization_code" or not all(isinstance(v, str) and v for v in f.values()):
        return _oauth_error("invalid_grant")
    access, refresh = _new_pair()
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
            "INSERT INTO oauth_tokens (token_hash, client_id, client_name, scope, created_at, expires_at,"
            " agent, role, lanes, refresh_hash, refresh_expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (sha256(access), r["client_id"], client["client_name"] if client else "client", r["scope"], _iso(now),
             _iso(now + timedelta(hours=ACCESS_HOURS)), r["agent"], r["role"], r["lanes"],
             sha256(refresh), _iso(now + timedelta(days=REFRESH_DAYS))))
    log.info("token issued")
    return _token_body(access, refresh, r["scope"])


def _refresh(form) -> JSONResponse:
    """Swap a refresh token for a new pair. The old refresh token stops working (rotation)."""
    raw, client_id = form.get("refresh_token"), form.get("client_id")
    if not isinstance(raw, str) or not raw.startswith("fxr_") or not isinstance(client_id, str):
        return _oauth_error("invalid_grant")
    access, refresh = _new_pair()
    with db.immediate() as conn:
        r = conn.execute("SELECT * FROM oauth_tokens WHERE refresh_hash = ?", (sha256(raw),)).fetchone()
        if (r is None or r["client_id"] != client_id or r["revoked_at"] or not r["refresh_expires_at"]
                or _expired(r["refresh_expires_at"])):
            return _oauth_error("invalid_grant")
        now = _now()
        conn.execute(
            "UPDATE oauth_tokens SET token_hash = ?, expires_at = ?, refresh_hash = ?, refresh_expires_at = ? WHERE id = ?",
            (sha256(access), _iso(now + timedelta(hours=ACCESS_HOURS)), sha256(refresh),
             _iso(now + timedelta(days=REFRESH_DAYS)), r["id"]))
    log.info("token refreshed")
    return _token_body(access, refresh, r["scope"])


@router.post("/oauth/revoke")
async def revoke(request: Request):
    """RFC 7009. The client sends an access or refresh token it holds. The answer is 200 either way."""
    if not TOKEN_LIMIT.allow(client_ip(request)):
        return _oauth_error("too_many_requests", "try again later", 429)
    try:
        form = await request.form()
    except Exception:
        return _json({})
    raw = form.get("token")
    if isinstance(raw, str) and raw:
        digest = sha256(raw)
        with db.connect() as conn:
            conn.execute("UPDATE oauth_tokens SET revoked_at = ? WHERE revoked_at IS NULL AND"
                         " (token_hash = ? OR refresh_hash = ?)", (_iso(_now()), digest, digest))
        log.info("revoke requested")
    return _json({})


# ---- bearer check (used by auth.py) ----------------------------------------

def lookup_token(raw: str) -> dict | None:
    """Return {id, scope, agent, role, lanes} of a valid OAuth access token, else None. Touch last_used_at.

    A token made before agents were added has no role: it keeps its old rights (Lucy, both lanes)."""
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
        role = r["role"] if r["role"] in agents.BY_NAME else "lucy"
        lanes = tuple(l for l in db.LANES if l in (r["lanes"] or "").split(",")) or db.LANES
        return {"id": r["id"], "scope": r["scope"], "agent": r["agent"] or "lucy", "role": role, "lanes": lanes}
    finally:
        conn.close()


def list_tokens() -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, client_name, agent, role, lanes, scope, created_at, last_used_at, revoked_at"
            " FROM oauth_tokens ORDER BY id").fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


_LIVE = "revoked_at IS NULL AND MAX(expires_at, COALESCE(refresh_expires_at, '')) > ?"


def count_connections() -> int:
    conn = db.connect()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM oauth_tokens WHERE {_LIVE}", (_iso(_now()),)).fetchone()[0]
    finally:
        conn.close()


def list_connections(offset: int, limit: int) -> list[dict]:
    """Connected agents (not revoked, not expired), newest first. Never returns a token or a hash."""
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, client_id, client_name, agent, role, lanes, scope, created_at, expires_at, last_used_at FROM oauth_tokens"
            f" WHERE {_LIVE} ORDER BY id DESC LIMIT ? OFFSET ?", (_iso(_now()), limit, offset)).fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        d = dict(r)
        d["agent"] = d["agent"] or "lucy"
        d["issued"] = d.pop("client_id") == ISSUED_CLIENT
        d["no_end"] = d["expires_at"] == _iso(NO_END)
        d["role"] = d["role"] if d["role"] in agents.BY_NAME else "lucy"
        d["lanes"] = [l for l in db.LANES if l in (d["lanes"] or "").split(",")] or list(db.LANES)
        out.append(d)
    return out


ISSUED_CLIENT = "owner-issued"
ISSUED_NAME = "관리자 발급 키"
KEY_DAYS = (30, 90, 365, 0)  # 0 = no end date (revoke it on the admin page)
NO_END = datetime(9999, 12, 31, tzinfo=timezone.utc)


def issue_key(agent: str, role: str, lanes: tuple[str, ...], scope: str, days: int) -> str:
    """Owner issues a fixed /mcp key for a client that cannot do OAuth (a plain API key field).

    It is an access token with no refresh token: the same role, lane and scope rules as an OAuth token.
    Only its hash is stored. The raw key is returned once, to show on the page."""
    if scope not in SCOPES or days not in KEY_DAYS or not lanes or not set(lanes) <= set(db.LANES):
        raise ValueError("bad key settings")
    raw = "fxo_" + secrets.token_urlsafe(32)
    now = _now()
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO oauth_tokens (token_hash, client_id, client_name, scope, created_at, expires_at, agent, role, lanes)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (sha256(raw), ISSUED_CLIENT, ISSUED_NAME, scope, _iso(now),
             _iso(now + timedelta(days=days) if days else NO_END), agent, role, ",".join(lanes)))
    log.info("key issued by owner")
    return raw


def revoke_token(token_id: int) -> bool:
    with db.connect() as conn:
        cur = conn.execute(
            "UPDATE oauth_tokens SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL", (_iso(_now()), token_id))
        return cur.rowcount > 0
