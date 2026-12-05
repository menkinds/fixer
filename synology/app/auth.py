"""Bearer token check for /api/ routes."""

import hmac
import os

from fastapi import Header, HTTPException, Request

from . import db
from .db import LANES

# token env name -> lanes the token may use
AGENT_NAME = {"FIXER_LUCY_TOKEN": "lucy", "FIXER_LARA_TOKEN": "lara", "FIXER_MOTOKO_TOKEN": "motoko"}
AGENT_LANES: dict[str, tuple[str, ...]] = {
    "FIXER_LUCY_TOKEN": LANES,
    "FIXER_LARA_TOKEN": ("personal",),
    "FIXER_MOTOKO_TOKEN": ("company",),
}


def agent_lanes(authorization: str | None = Header(default=None)) -> tuple[str, ...]:
    """Return the lanes of the caller. Raise 401 when the token is not valid."""
    scheme, _, token = (authorization or "").partition(" ")
    token = token.strip()
    found: tuple[str, ...] | None = None
    who: str | None = None
    if scheme.lower() == "bearer" and token:
        for env_name, lanes in AGENT_LANES.items():
            expected = os.environ.get(env_name, "")
            # Check every token. Never stop early. Empty env value never matches.
            if expected and hmac.compare_digest(token.encode(), expected.encode()):
                found, who = lanes, AGENT_NAME[env_name]
    if found is None:
        raise HTTPException(status_code=401, detail="invalid token", headers={"WWW-Authenticate": "Bearer"})
    try:
        db.touch_agent(who)  # type: ignore[arg-type]
    except Exception:  # noqa: BLE001 - presence is best effort
        pass
    return found


def require_lane(lanes: tuple[str, ...], lane: str) -> None:
    if lane not in lanes:
        raise HTTPException(status_code=403, detail="lane not allowed for this token")


def mcp_caller(request: Request, authorization: str | None = Header(default=None)) -> tuple[tuple[str, ...], str]:
    """Return (lanes, scope) for /mcp. Lane tokens first, then OAuth access tokens. Raise 401 otherwise."""
    try:
        return agent_lanes(authorization), "write"
    except HTTPException:
        pass
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        from . import oauth

        scope = oauth.lookup_token(token.strip())
        if scope is not None:
            return LANES, scope  # same lanes as FIXER_LUCY_TOKEN
    raise HTTPException(
        status_code=401, detail="invalid token",
        headers={"WWW-Authenticate": f'Bearer realm="fixer", resource_metadata="{_meta_url(request)}"'})


def _meta_url(request: Request) -> str:
    from . import oauth

    return oauth.resource_metadata_url(request)
