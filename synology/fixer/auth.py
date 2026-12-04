"""Bearer token check for /api/ routes."""

import hmac
import os

from fastapi import Header, HTTPException

from .db import LANES

# token env name -> lanes the token may use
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
    if scheme.lower() == "bearer" and token:
        for env_name, lanes in AGENT_LANES.items():
            expected = os.environ.get(env_name, "")
            # Check every token. Never stop early. Empty env value never matches.
            if expected and hmac.compare_digest(token.encode(), expected.encode()):
                found = lanes
    if found is None:
        raise HTTPException(status_code=401, detail="invalid token", headers={"WWW-Authenticate": "Bearer"})
    return found


def require_lane(lanes: tuple[str, ...], lane: str) -> None:
    if lane not in lanes:
        raise HTTPException(status_code=403, detail="lane not allowed for this token")
