"""Server-rendered web UI (Korean). No login. Cloudflare Access sits in front later.

Every route has the lane in the URL. A route never reads or writes another lane.
"""

from datetime import timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from . import db, flow, flowsvg, tachikoma
from .config import load_settings
from .icons import icon

templates = Jinja2Templates(directory=str(Path(__file__).with_name("templates")))
templates.env.globals["icon"] = icon


def kst(ts: str | None) -> str:
    """UTC ISO time as `MM-DD HH:MM KST`."""
    dt = db.parse_ts(ts)
    if dt is None:
        return ""
    return dt.astimezone(timezone(timedelta(hours=9))).strftime("%m-%d %H:%M KST")


templates.env.filters["kst"] = kst

LANE_LABEL = {"personal": "개인", "company": "회사"}
LANE_ICON = {"personal": "user", "company": "building-2"}
STATUS_LABEL = {
    "new": "인박스", "held": "보류", "prep": "준비", "approved": "승인됨", "queued": "대기",
    "running": "실행 중", "done": "완료", "failed": "실패", "escalated": "상위 전달",
    "closed": "종료", "archived": "보관", "needs_answer": "답변 대기",
}
TRIAGE_CHOICES = [("", "미정"), ("now", "바로"), ("later", "나중"), ("prep", "준비 필요")]
# Sections of the list page. Statuses not named here go to "기타".
SECTIONS = [("new", "인박스"), ("held", "보류"), ("prep", "준비"), ("approved", "승인됨"),
            ("needs_answer", "답변 대기"), ("archived", "보관")]

PRIORITY_TABS = [("", "전체"), ("now", "바로"), ("later", "나중"), ("prep", "준비 필요"), ("none", "미정")]
PRIORITY_TABS_KEYS = {k for k, _ in PRIORITY_TABS}

templates.env.globals.update(PRIORITY_TABS=PRIORITY_TABS)
templates.env.globals.update(
    TRIAGE_LABEL=dict(TRIAGE_CHOICES), LANE_LABEL=LANE_LABEL, LANE_ICON=LANE_ICON, STATUS_LABEL=STATUS_LABEL, TRIAGE_CHOICES=TRIAGE_CHOICES
)

router = APIRouter()


def _lane(lane: str) -> str:
    if lane not in db.LANES:
        raise HTTPException(status_code=404)
    return lane


def _task(lane: str, task_id: str) -> dict:
    task = db.get_task(task_id)
    if task is None or task["lane"] != lane:  # A task of another lane is "not found" here.
        raise HTTPException(status_code=404)
    return task


def repo_choices(lane: str) -> list[str]:
    """Known repositories for the form: FIXER_REPOS plus repos on tasks of this lane only."""
    found: list[str] = []
    for item in load_settings().values["FIXER_REPOS"].split(","):
        try:
            repo = db.norm_repo(item.strip())
        except db.TaskError:
            continue
        if repo:
            found.append(repo)
    found += [t["repo"] for t in db.list_tasks(lane) if t["repo"]]
    return list(dict.fromkeys(found))


def _page(request: Request, name: str, status_code: int = 200, **ctx) -> HTMLResponse:
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    st = flow.state()
    return _page(request, "home.html", lane=None, st=st, flow_svg=flowsvg.render(st))


@router.get("/flow.json")
def flow_json():
    """Poll target of the home page. No bearer token. No secret, prompt, or answer text."""
    return JSONResponse(flow.state(), headers={"Cache-Control": "no-store"})


def _usage_view() -> dict | None:
    from . import usage

    return usage.view(usage.latest())


@router.get("/questions", response_class=HTMLResponse)
def questions_page(request: Request):
    """Open questions from Lara, newest first. Read only. Lucy answers through MCP."""
    return _page(request, "questions.html", lane=None, active="questions",
                 questions=db.list_questions("open"))


@router.get("/{lane}", response_class=HTMLResponse)
def lane_page(request: Request, lane: str, p: str = ""):
    _lane(lane)
    tasks = db.list_tasks(lane)
    # Priority tab = triage value. "" is all, "none" is tasks without triage.
    if p not in PRIORITY_TABS_KEYS:
        p = ""
    if p:
        tasks = [t for t in tasks if (t["triage"] or "none") == p]
    named = {s for s, _ in SECTIONS}
    groups = [(label, [t for t in tasks if t["status"] == s]) for s, label in SECTIONS]
    groups.append(("기타", [t for t in tasks if t["status"] not in named]))
    return _page(request, "lane.html", lane=lane, groups=groups, tab=p, usage=_usage_view() if lane == "personal" else None)


@router.get("/{lane}/new", response_class=HTMLResponse)
def new_form(request: Request, lane: str):
    _lane(lane)
    return _page(request, "new.html", lane=lane, error=None, form={}, repos=repo_choices(lane))


@router.post("/{lane}/tasks")
def create(request: Request, lane: str, title: str = Form(""), body: str = Form(""), triage: str = Form(""),
           repo: str = Form(""), prompt: str = Form(""), timeout_min: str = Form(""), base: str = Form("")):
    _lane(lane)
    try:
        task = db.create_task(lane, title, body, triage, repo, prompt, timeout_min, base)
    except db.TaskError as e:
        form = {"title": title, "body": body, "triage": triage, "repo": repo, "prompt": prompt,
                "timeout_min": timeout_min, "base": base}
        return _page(request, "new.html", e.code, lane=lane, error=e.message, form=form, repos=repo_choices(lane))
    tachikoma.kick()
    return RedirectResponse(f"/{lane}/tasks/{task['id']}", status_code=303)


@router.get("/{lane}/tasks/{task_id}", response_class=HTMLResponse)
def detail(request: Request, lane: str, task_id: str):
    _lane(lane)
    return _page(request, "task.html", lane=lane, task=_task(lane, task_id), error=None, repos=repo_choices(lane))


@router.post("/{lane}/tasks/{task_id}")
def edit(request: Request, lane: str, task_id: str,
         title: str = Form(""), body: str = Form(""), triage: str = Form(""), repo: str = Form(""),
         prompt: str = Form(""), timeout_min: str = Form(""), base: str = Form("")):
    _lane(lane)
    _task(lane, task_id)
    try:
        db.update_task(task_id, {"title": title, "body": body, "triage": triage, "repo": repo, "prompt": prompt,
                                 "timeout_min": timeout_min, "base": base})
    except db.TaskError as e:
        task = {**_task(lane, task_id), "title": title, "body": body, "repo": repo, "prompt": prompt,
                "timeout_min": timeout_min, "base": base}
        return _page(request, "task.html", e.code, lane=lane, task=task, error=e.message, repos=repo_choices(lane))
    tachikoma.kick()
    return RedirectResponse(f"/{lane}/tasks/{task_id}", status_code=303)


@router.post("/{lane}/tasks/{task_id}/approve")
def approve(request: Request, lane: str, task_id: str):
    _lane(lane)
    task = _task(lane, task_id)
    try:
        db.approve_task(task_id)
    except db.TaskError as e:
        return _page(request, "task.html", e.code, lane=lane, task=task, error="기획서 승인은 준비 상태에서만 할 수 있습니다.", repos=repo_choices(lane))
    tachikoma.kick()
    return RedirectResponse(f"/{lane}/tasks/{task_id}", status_code=303)
