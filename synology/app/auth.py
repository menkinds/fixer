"""Bearer token check for /api/ routes."""

import hmac
import os

from fastapi import Header, HTTPException, Request

from . import db
from .db import LANES

# token env name -> lanes the token may use
AGENT_NAME = {"FIXER_LUCY_TOKEN": "lucy", "FIXER_LARA_TOKEN": "lara", "FIXER_MOTOKO_TOKEN": "motoko",
              "FIXER_HERMES_TOKEN": "hermes"}
AGENT_LANES: dict[str, tuple[str, ...]] = {
    "FIXER_LUCY_TOKEN": LANES,
    "FIXER_LARA_TOKEN": ("personal",),
    "FIXER_MOTOKO_TOKEN": ("company",),
    "FIXER_HERMES_TOKEN": ("personal",),  # Hermes never sees company tasks
}
# The Hermes token works only on /mcp, where the tool list is limited on the server. It is not valid on /api/.
MCP_ONLY = ("hermes",)


def _identify(authorization: str | None) -> tuple[tuple[str, ...], str] | None:
    """Return (lanes, agent name) for a valid lane token, else None. Checks every token, never stops early."""
    scheme, _, token = (authorization or "").partition(" ")
    token = token.strip()
    found: tuple[tuple[str, ...], str] | None = None
    if scheme.lower() == "bearer" and token:
        for env_name, lanes in AGENT_LANES.items():
            expected = os.environ.get(env_name, "")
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


def mcp_caller(request: Request, authorization: str | None = Header(default=None)) -> tuple[tuple[str, ...], str, str | None]:
    """Return (lanes, scope, role) for /mcp. Lane tokens first, then OAuth access tokens. Raise 401 otherwise.

    role is the agent name of a lane token (lucy, lara, motoko, hermes), or None for an OAuth token.
    """
    found = _identify(authorization)
    if found is not None:
        _touch(found[1])
        return found[0], "write", found[1]
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        from . import oauth

        scope = oauth.lookup_token(token.strip())
        if scope is not None:
            return LANES, scope, None  # same lanes as FIXER_LUCY_TOKEN
    raise HTTPException(
        status_code=401, detail="invalid token",
        headers={"WWW-Authenticate": f'Bearer realm="fixer", resource_metadata="{_meta_url(request)}"'})


def _meta_url(request: Request) -> str:
    from . import oauth

    return oauth.resource_metadata_url(request)
