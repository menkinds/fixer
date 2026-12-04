"""JSON API for agents. Every route needs a bearer token."""

from fastapi import APIRouter, Body, Depends, HTTPException

from . import db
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
    extra = set(payload) - {"lane", "title", "body", "triage"}
    if extra:
        raise HTTPException(status_code=400, detail="unknown field")
    try:
        return db.create_task(lane, payload.get("title"), payload.get("body"), payload.get("triage"))
    except db.TaskError as e:
        raise _fail(e)


@router.patch("/tasks/{task_id}")
def patch_task(task_id: str, payload: dict = Body(...), lanes: tuple[str, ...] = Depends(agent_lanes)) -> dict:
    _task_for(task_id, lanes)
    if "lane" in payload:
        raise HTTPException(status_code=400, detail="lane cannot change")
    if set(payload) - {"title", "body", "triage"}:
        raise HTTPException(status_code=400, detail="unknown field")
    try:
        return db.update_task(task_id, payload)
    except db.TaskError as e:
        raise _fail(e)


@router.post("/tasks/{task_id}/approve")
def approve(task_id: str, lanes: tuple[str, ...] = Depends(agent_lanes)) -> dict:
    _task_for(task_id, lanes)
    try:
        return db.approve_task(task_id)
    except db.TaskError as e:
        raise _fail(e)
