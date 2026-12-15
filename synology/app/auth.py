"""Bearer token check for /api/ routes."""

import hmac
import os

from fastapi import Header, HTTPException, Request

from . import agents, db
from .db import LANES

# token env name -> lanes / agent name, from the one agent table in agents.py
# (legacy fixed tokens only; an OAuth agent has no env key)
AGENT_NAME = {a.token_env: a.name for a in agents.AGENTS if a.token_env}
AGENT_LANES: dict[str, tuple[str, ...]] = {a.token_env: a.lanes for a in agents.AGENTS if a.token_env}
# These tokens work only on /mcp, where the tool list is limited on the server. They are not valid on /api/.
# the layout checker was renamed debug -> eyes; the old .env key keeps working until it is changed
OLD_TOKEN_ENV = {"FIXER_EYES_TOKEN": "FIXER_DEBUG_TOKEN"}


def token_value(env_name: str) -> str:
    return os.environ.get(env_name) or os.environ.get(OLD_TOKEN_ENV.get(env_name, ""), "")


MCP_ONLY = tuple(a.name for a in agents.AGENTS if a.mcp_only)


def _identify(authorization: str | None) -> tuple[tuple[str, ...], str] | None:
    """Return (lanes, agent name) for a valid lane token, else None. Checks every token, never stops early."""
    scheme, _, token = (authorization or "").partition(" ")
    token = token.strip()
    found: tuple[tuple[str, ...], str] | None = None
    if scheme.lower() == "bearer" and token:
        for env_name, lanes in AGENT_LANES.items():
            expected = token_value(env_name)
            # Empty env value never matches.
            if expected and hmac.compare_digest(token.encode(), expected.encode()):
                found = (lanes, AGENT_NAME[env_name])
    return found


def _touch(who: str) -> None:
    try:
        db.touch_agent(who)
    except Exception:  # noqa: BLE001 - presence is best effort
        pass


def agent_lanes(authorization: str | None = Header(default=None)) -> tuple[str, ...]:
    """Return the lanes of the caller for /api/. Raise 401 when the token is not valid, 403 for an MCP-only token."""
    found = _identify(authorization)
    if found is None:
        raise HTTPException(status_code=401, detail="invalid token", headers={"WWW-Authenticate": "Bearer"})
    lanes, who = found
    if who in MCP_ONLY:
        raise HTTPException(status_code=403, detail="this token works only on /mcp")
    _touch(who)
    return lanes


def require_lane(lanes: tuple[str, ...], lane: str) -> None:
    if lane not in lanes:
        raise HTTPException(status_code=403, detail="lane not allowed for this token")


def mcp_caller(request: Request, authorization: str | None = Header(default=None)) -> tuple[tuple[str, ...], str, str | None, str]:
    """Return (lanes, scope, role, actor) for /mcp. Legacy lane tokens first, then OAuth access tokens. Raise 401 otherwise.

    role picks the tool list in agents.AGENTS. actor is the agent name recorded on every write. A legacy token has
    role = actor = its agent name. An OAuth token has the name, role and lanes the owner chose on the consent screen.
    """
    found = _identify(authorization)
    if found is not None:
        _touch(found[1])
        return found[0], "write", found[1], found[1]
    raw = _mcp_key(request, authorization)
    if raw:
        from . import oauth

        t = oauth.lookup_token(raw)
        if t is not None:
            # the home page shows when a known agent was last seen. A token named "miu" with role muse counts as muse.
            seen = t["agent"] if t["agent"] in agents.BY_NAME else t["role"] if t["role"] in agents.FIXED_NAME else None
            if seen:
                _touch(seen)
            return t["lanes"], t["scope"], t["role"], t["agent"]
    raise HTTPException(
        status_code=401, detail="invalid token",
        headers={"WWW-Authenticate": f'Bearer realm="fixer", resource_metadata="{_meta_url(request)}"'})


def _mcp_key(request: Request, authorization: str | None) -> str:
    """The OAuth or owner-issued key from `Authorization: Bearer <key>`.
    Clients with a plain API key field may send `Authorization: <key>` or `X-Api-Key: <key>` instead (fxo_ keys only)."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        return token.strip()
    for value in ((authorization or "").strip(), request.headers.get("x-api-key", "").strip()):
        if value.startswith("fxo_") and " " not in value:
            return value
    return ""


def _meta_url(request: Request) -> str:
    from . import oauth

    return oauth.resource_metadata_url(request)
