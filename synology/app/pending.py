"""GET /agent-pending: a cheap open-question counter for agents that can only do a plain HTTP GET.

FIXER_PENDING_KEYS holds `agent:key,agent:key`. The key picks the agent; the caller cannot pick another one.
Only the levels hermes, muse and lucy are supported. owner is never supported (owner questions stay private).
The answer holds only the agent name, a count and a short hash. No text, ids, task ids or repo names.
Key values are never logged. There is no rate limit: the app has no rate limit helper.
"""

import hashlib
import hmac
import os

from fastapi import APIRouter, Header, HTTPException, Query, Response

from . import agents, db

router = APIRouter()
PATH = "/agent-pending"
LEVELS = ("hermes", "muse", "lucy")  # route_to value of a question held at that level; lucy also holds NULL


def _config() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for part in os.environ.get("FIXER_PENDING_KEYS", "").split(","):
        name, _, key = part.strip().partition(":")
        name, key = name.strip().lower(), key.strip()
        if name in LEVELS and key:
            out.append((name, key))
    return out


def _find(cfg: list[tuple[str, str]], given: str) -> str | None:
    found = None
    for name, key in cfg:  # no early exit: same work for every key
        if hmac.compare_digest(key.encode(), given.encode()) and found is None:
            found = name
    return found


def _lanes(agent: str) -> tuple[str, ...]:
    a = agents.BY_NAME.get(agent)
    return a.lanes if a else ()


def count_open(agent: str) -> tuple[int, str]:
    lanes = _lanes(agent)
    if not lanes:
        return 0, ""
    level = "COALESCE(route_to, 'lucy') = ?" if agent == "lucy" else "route_to = ?"
    marks = ",".join("?" * len(lanes))
    where = f"status = 'open' AND {level} AND lane IN ({marks})"
    args = (agent, *lanes)
    conn = db.connect()
    try:
        n = conn.execute(f"SELECT COUNT(*) FROM questions WHERE {where}", args).fetchone()[0]
        row = conn.execute(f"SELECT id FROM questions WHERE {where} ORDER BY created_at DESC, rowid DESC LIMIT 1",
                           args).fetchone()
    finally:
        conn.close()
    return n, hashlib.sha256(row[0].encode()).hexdigest()[:8] if row else ""


@router.get(PATH, include_in_schema=False)
def agent_pending(response: Response, key: str | None = Query(default=None),
                  authorization: str | None = Header(default=None)) -> dict:
    cfg = _config()
    if not cfg:
        raise HTTPException(404)
    response.headers["Cache-Control"] = "no-store"
    given = key or ""
    if authorization and authorization[:7].lower() == "bearer ":
        given = authorization[7:].strip()
    agent = _find(cfg, given) if given else None
    if agent is None:
        raise HTTPException(401)
    n, h = count_open(agent)
    return {"agent": agent, "open": n, "latest_id_hash": h}
