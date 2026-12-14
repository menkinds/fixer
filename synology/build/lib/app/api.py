"""JSON API for agents. Every route needs a bearer token."""

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Response

from . import attachments, db, events, gtasks_import, mcp, repo_pick, tachikoma
from .auth import agent_lanes, require_lane

router = APIRouter(prefix="/api", dependencies=[Depends(agent_lanes)])


def _fail(e: db.TaskError) -> HTTPException:
    return HTTPException(status_code=e.code, detail=e.message)


def _task_for(task_id: str, lanes: tuple[str, ...]) -> dict:
    task = db.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="task not found")
    require_lane(lanes, task["lane"])
    return task


@router.get("/tasks")
def list_tasks(lane: str, lanes: tuple[str, ...] = Depends(agent_lanes)) -> list[dict]:
    if lane not in db.LANES:
        raise HTTPException(status_code=422, detail="lane must be personal or company")
    require_lane(lanes, lane)
    return db.list_tasks(lane)


@router.get("/tasks/{task_id}")
def get_task(task_id: str, lanes: tuple[str, ...] = Depends(agent_lanes)) -> dict:
    return _task_for(task_id, lanes)


@router.post("/tasks", status_code=201)
def create_task(payload: dict = Body(...), lanes: tuple[str, ...] = Depends(agent_lanes)) -> dict:
    lane = payload.get("lane")
    if lane not in db.LANES:
        raise HTTPException(status_code=422, detail="lane must be personal or company")
    require_lane(lanes, lane)
    extra = set(payload) - {"lane", "title", "body", "triage", "repo", "prompt", "timeout_min", "base", "extra_repos", "priority"}
    if extra:
        raise HTTPException(status_code=400, detail="unknown field")
    repo = payload.get("repo")
    if not repo and isinstance(payload.get("title"), str):  # no repo: Hermes picks one from the known repos
        from . import ui
        repo = repo_pick.pick(lambda: ui.repo_choices(lane), payload["title"], payload.get("body") or "",
                              payload.get("prompt") or "") if not payload.get("extra_repos") else repo
    try:
        task = db.create_task(lane, payload.get("title"), payload.get("body"), payload.get("triage"),
                              repo, payload.get("prompt"), payload.get("timeout_min"),
                              payload.get("base"), payload.get("extra_repos"), payload.get("priority"))
        tachikoma.kick()
        return task
    except db.TaskError as e:
        raise _fail(e)


@router.patch("/tasks/{task_id}")
def patch_task(task_id: str, payload: dict = Body(...), lanes: tuple[str, ...] = Depends(agent_lanes)) -> dict:
    _task_for(task_id, lanes)
    if "lane" in payload:
        raise HTTPException(status_code=400, detail="lane cannot change")
    if set(payload) - {"title", "body", "triage", "repo", "prompt", "timeout_min", "base", "extra_repos", "priority"}:
        raise HTTPException(status_code=400, detail="unknown field")
    try:
        task = db.update_task(task_id, payload)
        tachikoma.kick()
        return task
    except db.TaskError as e:
        raise _fail(e)


@router.post("/tasks/{task_id}/approve")
def approve(task_id: str, lanes: tuple[str, ...] = Depends(agent_lanes)) -> dict:
    _task_for(task_id, lanes)
    try:
        task = db.approve_task(task_id)
        tachikoma.kick()
        return task
    except db.TaskError as e:
        raise _fail(e)


@router.post("/questions", status_code=201)
def ask_lucy(payload: dict = Body(...), lanes: tuple[str, ...] = Depends(agent_lanes)) -> dict:
    """Ask Lucy a question (same as the MCP tool ask_lucy). The lane comes from the token."""
    if set(payload) - {"title", "body", "agent", "task_id", "repo", "pr"}:
        raise HTTPException(status_code=400, detail="unknown field")
    try:
        return mcp.ask_lucy(payload, lanes)
    except mcp.ToolFail as e:
        raise HTTPException(status_code=e.code, detail=e.message)


@router.post("/events", status_code=201)
def add_event(payload: dict = Body(...), lanes: tuple[str, ...] = Depends(agent_lanes)) -> dict:
    """Store one 문서함 event from a worker such as claude-runner. No Telegram. Kind is always runner."""
    if set(payload) - {"actor", "result", "task_id", "repo", "pr", "note", "tags"}:
        raise HTTPException(status_code=400, detail="unknown field")
    if payload.get("result") not in events.RESULTS:
        raise HTTPException(status_code=400, detail="result must be one of: " + ", ".join(events.RESULTS))
    for k in ("actor", "task_id", "repo", "pr", "note"):
        if payload.get(k) is not None and not isinstance(payload[k], str):
            raise HTTPException(status_code=400, detail=f"{k} must be text")
    tags = payload.get("tags")
    if tags is not None and not isinstance(tags, (list, str)):
        raise HTTPException(status_code=400, detail="tags must be a list or text")
    if payload.get("task_id"):
        require_lane(lanes, _task_for(payload["task_id"], lanes)["lane"])
    actor = events.clean_tags(payload.get("actor") or "claude-runner") or "claude-runner"
    ev = events.record("runner", payload["result"], actor=actor, task_id=payload.get("task_id"),
                       repo=payload.get("repo"), pr=payload.get("pr"), note=payload.get("note"),
                       notify=False, tags=tags)
    if ev is None:
        raise HTTPException(status_code=500, detail="event could not be stored")
    return ev


@router.post("/import")
def import_snapshot(payload=Body(...), lanes: tuple[str, ...] = Depends(agent_lanes)) -> dict:
    """Copy a Google Tasks snapshot. Only a token that may use both lanes. No dispatch."""
    for lane in db.LANES:
        require_lane(lanes, lane)
    dry_run, data = False, payload
    if isinstance(payload, dict) and "data" in payload and "lists" not in payload and "items" not in payload:
        dry_run, data = payload.get("dry_run") is True, payload["data"]
    try:
        return gtasks_import.build_report(data, dry_run)
    except gtasks_import.SnapshotError as e:
        raise HTTPException(status_code=400, detail=str(e))


# This route does not use the router-wide bearer check. It takes a lane bearer token or a signed query.
file_router = APIRouter(prefix="/api")


@file_router.get("/attachments/{att_id}")
def download_attachment(att_id: str, exp: str | None = None, sig: str | None = None,
                        authorization: str | None = Header(default=None)) -> Response:
    att = attachments.get(att_id)
    if exp is not None or sig is not None:
        ok = attachments.verify(att_id, exp, sig)
        if not ok:
            raise HTTPException(status_code=401, detail="invalid or expired signature")
    else:
        lanes = agent_lanes(authorization)  # raises 401
        task = db.get_task(att["task_id"]) if att else None
        if task is None:
            raise HTTPException(status_code=404, detail="attachment not found")
        require_lane(lanes, task["lane"])
    data = attachments.read_bytes(att) if att else None
    if att is None or data is None:
        raise HTTPException(status_code=404, detail="attachment not found")
    return Response(content=data, media_type=att["mime"], headers={"Cache-Control": "private, no-store",
                                                                  "X-Content-Type-Options": "nosniff"})
