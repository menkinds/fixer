"""MCP server (streamable HTTP, JSON responses) at POST /mcp.

Same bearer tokens and lane rules as /api/. A tool never reads or writes a lane the token may not use.
"""

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from . import db, oauth, tachikoma
from .auth import mcp_caller
from .logging_setup import get_logger

log = get_logger("fixer.mcp")
router = APIRouter()

PROTOCOL = "2025-06-18"
SUPPORTED = ("2025-06-18", "2025-03-26", "2024-11-05")


def _schema(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


_S = {"type": "string"}
_LANE = {"type": "string", "enum": list(db.LANES)}
_TRIAGE = {"type": "string", "enum": ["", *db.TRIAGES]}
_TASK_FIELDS = {"title": _S, "body": _S, "triage": _TRIAGE, "repo": _S, "prompt": _S,
                "timeout_min": {"type": ["integer", "string"]}, "base": _S}

TOOLS = [
    ("list_tasks", "List tasks. Without lane, list every lane the token may use.",
     _schema({"lane": _LANE})),
    ("get_task", "Get one task by id.", _schema({"id": _S}, ["id"])),
    ("create_task", "Create a task.", _schema({"lane": _LANE, **_TASK_FIELDS}, ["lane", "title"])),
    ("update_task", "Edit a task. A lane change is not allowed.", _schema({"id": _S, **_TASK_FIELDS}, ["id"])),
    ("approve_plan", "Approve the plan of a task. Valid when status is prep.", _schema({"id": _S}, ["id"])),
    ("claim_task", "The bot of the lane takes an eligible task, or confirms its claim.",
     _schema({"id": _S}, ["id"])),
    ("report_result", "Set a task to done or failed.",
     _schema({"id": _S, "result": {"type": "string", "enum": ["done", "failed"]},
              "job_id": _S, "pr_url": _S, "note": _S}, ["id", "result"])),
    ("list_questions", "List questions that Lara asked under `## 질문`. Default status is open.",
     _schema({"status": {"type": "string", "enum": list(db.QUESTION_STATUSES)}})),
    ("answer_question",
     "Answer one open question. action: follow_up (start a hook job on the same branch and PR), "
     "close (store the answer, start no job), escalate (make a personal [확인] task for the owner).",
     _schema({"id": _S, "answer": _S, "action": {"type": "string", "enum": ["follow_up", "close", "escalate"]}},
             ["id", "action"])),
    ("report_usage",
     "Report the usage of an agent for the FIXER home page. Needs a token with both lanes (Lucy).",
     _schema({"agent": {"type": "string", "enum": list(db.REPORT_AGENTS)},
              "percent_used": {"type": "number", "minimum": 0, "maximum": 100}, "plan_note": _S},
             ["percent_used"])),
]
ANSWER_MAX = 5000


class ToolFail(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def _need_lane(lanes: tuple[str, ...], lane: str) -> None:
    if lane not in lanes:
        raise ToolFail(403, "lane not allowed for this token")


def _task_for(args: dict, lanes: tuple[str, ...]) -> dict:
    task_id = args.get("id")
    if not isinstance(task_id, str):
        raise ToolFail(400, "id is required")
    task = db.get_task(task_id)
    if task is None:
        raise ToolFail(404, "task not found")
    _need_lane(lanes, task["lane"])
    return task


def _fields(args: dict, allowed: set[str]) -> dict:
    return {k: args[k] for k in allowed if k in args}


def _answer_question(args: dict, lanes: tuple[str, ...]) -> dict:
    qid, action, answer = args.get("id"), args.get("action"), args.get("answer")
    if not isinstance(qid, str):
        raise ToolFail(400, "id is required")
    if action not in ("follow_up", "close", "escalate"):
        raise ToolFail(400, "action must be follow_up, close, or escalate")
    if answer is not None and not isinstance(answer, str):
        raise ToolFail(400, "answer must be text")
    answer = (answer or "").strip() or None
    if answer and len(answer) > ANSWER_MAX:
        raise ToolFail(400, f"answer is too long (max {ANSWER_MAX})")
    if action == "follow_up" and not answer:
        raise ToolFail(400, "answer is required for follow_up")
    q = db.get_question(qid)
    if q is None:
        raise ToolFail(404, "question not found")
    _need_lane(lanes, q["lane"])
    out: dict = {}
    if action == "follow_up":
        out["task"] = tachikoma.send_follow_up(qid, answer)  # type: ignore[arg-type]
    elif action == "close":
        db.close_question(qid, answer)
    else:
        out["escalation_task"] = db.escalate_question(qid, answer)
    out["question"] = db.get_question(qid)
    out.setdefault("task", db.get_task(q["task_id"]))
    return out


def _report_usage(args: dict, lanes: tuple[str, ...]) -> dict:
    if not set(db.LANES) <= set(lanes):
        raise ToolFail(403, "report_usage needs a token with both lanes")
    agent = args.get("agent", "lucy")
    if agent not in db.REPORT_AGENTS:
        raise ToolFail(400, "agent must be lucy or motoko")
    pct = args.get("percent_used")
    if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not 0 <= pct <= 100:
        raise ToolFail(400, "percent_used must be a number from 0 to 100")
    note = args.get("plan_note")
    if note is not None and not isinstance(note, str):
        raise ToolFail(400, "plan_note must be text")
    note = " ".join((note or "").split())[:200] or None
    return db.record_agent_usage(agent, float(pct), note)


def call_tool(name: str, args: dict, lanes: tuple[str, ...]):
    if name == "list_tasks":
        lane = args.get("lane")
        if lane is not None:
            if lane not in db.LANES:
                raise ToolFail(400, "lane must be personal or company")
            _need_lane(lanes, lane)
            return db.list_tasks(lane)
        return [t for lane in lanes for t in db.list_tasks(lane)]
    if name == "get_task":
        return _task_for(args, lanes)
    if name == "create_task":
        lane = args.get("lane")
        if lane not in db.LANES:
            raise ToolFail(400, "lane must be personal or company")
        _need_lane(lanes, lane)
        task = db.create_task(lane, args.get("title"), args.get("body"), args.get("triage"),
                              args.get("repo"), args.get("prompt"), args.get("timeout_min"), args.get("base"))
        tachikoma.kick()
        return task
    if name == "update_task":
        if "lane" in args:
            raise ToolFail(400, "lane cannot change")
        _task_for(args, lanes)
        task = db.update_task(args["id"], _fields(args, set(_TASK_FIELDS)))
        tachikoma.kick()
        return task
    if name == "approve_plan":
        _task_for(args, lanes)
        task = db.approve_task(args["id"])
        tachikoma.kick()
        return task
    if name == "claim_task":
        task = _task_for(args, lanes)
        return db.claim_task(task["id"], db.LANE_BOT[task["lane"]])
    if name == "report_result":
        task = _task_for(args, lanes)
        return db.report_result(task["id"], args.get("result"), args.get("job_id"), args.get("pr_url"), args.get("note"))
    if name == "list_questions":
        return db.list_questions(args.get("status", "open"), lanes)
    if name == "answer_question":
        return _answer_question(args, lanes)
    if name == "report_usage":
        return _report_usage(args, lanes)
    raise KeyError(name)


def _ok(rid, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def _err(rid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def handle(msg, lanes: tuple[str, ...], scope: str = "write") -> dict | None:
    """Handle one JSON-RPC message. Return None for a notification."""
    import json

    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return _err(msg.get("id") if isinstance(msg, dict) else None, -32600, "invalid request")
    method, rid, params = msg["method"], msg.get("id"), msg.get("params") or {}
    if "id" not in msg:
        return None
    if method == "initialize":
        asked = params.get("protocolVersion") if isinstance(params, dict) else None
        return _ok(rid, {
            "protocolVersion": asked if asked in SUPPORTED else PROTOCOL,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "fixer", "version": _version()},
        })
    if method == "ping":
        return _ok(rid, {})
    if method == "tools/list":
        return _ok(rid, {"tools": [{"name": n, "description": d, "inputSchema": s} for n, d, s in TOOLS]})
    if method == "tools/call":
        name = params.get("name") if isinstance(params, dict) else None
        args = params.get("arguments") or {}
        if name not in {t[0] for t in TOOLS} or not isinstance(args, dict):
            return _err(rid, -32602, "unknown tool or bad arguments")
        try:
            if scope == "read" and name not in oauth.READ_TOOLS:
                raise ToolFail(403, "token scope is read only")
            data = call_tool(name, args, lanes)
            text, is_error = json.dumps(data, ensure_ascii=False), False
        except ToolFail as e:
            text, is_error = json.dumps({"error": e.message, "code": e.code}), True
        except db.TaskError as e:
            text, is_error = json.dumps({"error": e.message, "code": e.code}), True
        if is_error:
            log.info("tool %s failed", name)
        return _ok(rid, {"content": [{"type": "text", "text": text}], "isError": is_error})
    return _err(rid, -32601, "method not found")


def _version() -> str:
    from . import __version__
    return __version__


@router.post("/mcp")
async def mcp_post(request: Request, caller: tuple[tuple[str, ...], str] = Depends(mcp_caller)):
    lanes, scope = caller
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse(_err(None, -32700, "parse error"), status_code=400)
    if isinstance(body, list):
        out = [r for r in (handle(m, lanes, scope) for m in body) if r is not None]
        return JSONResponse(out) if out else Response(status_code=202)
    out = handle(body, lanes, scope)
    return JSONResponse(out) if out is not None else Response(status_code=202)


@router.get("/mcp")
def mcp_get(_: tuple = Depends(mcp_caller)):
    return Response(status_code=405, headers={"Allow": "POST"})
