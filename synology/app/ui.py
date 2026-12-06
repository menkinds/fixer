"""Server-rendered web UI (Korean). No login. Cloudflare Access sits in front later.

Every route has the lane in the URL. A route never reads or writes another lane.
"""

import re
from datetime import timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from . import attachments, db, events, flow, flowsvg, lucy_webhook, tachikoma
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
# Sections of the list page, in flow order. Each has a key, a label, a Lucide icon,
# the statuses it holds, and whether it is open by default. Statuses not named go to "기타".
SECTIONS = [
    ("inbox", "인박스", "inbox", ("new",), True),
    ("answer", "답변 대기", "circle-help", ("needs_answer",), True),
    ("ready", "준비·승인", "list-checks", ("prep", "approved"), True),
    ("active", "진행 중", "play", ("queued", "running"), True),
    ("held", "보류", "pause", ("held",), False),
    ("finished", "완료·종료", "check", ("done", "failed", "escalated", "closed"), False),
    ("archived", "보관", "archive", ("archived",), False),
]

PRIORITY_TABS = [("", "전체"), ("now", "바로"), ("later", "나중"), ("prep", "준비 필요"), ("none", "미정")]
PRIORITY_TABS_KEYS = {k for k, _ in PRIORITY_TABS}

templates.env.globals.update(PRIORITY_TABS=PRIORITY_TABS)
templates.env.globals.update(
    TRIAGE_LABEL=dict(TRIAGE_CHOICES), LANE_LABEL=LANE_LABEL, LANE_ICON=LANE_ICON, STATUS_LABEL=STATUS_LABEL, TRIAGE_CHOICES=TRIAGE_CHOICES
)


def dispatch_reason(task: dict) -> str:
    """Short Korean reason why a task went up to the owner (from dispatch_note). Empty when none."""
    if task.get("status") != "escalated":
        return ""
    note = task.get("dispatch_note") or ""
    m = re.search(r"HTTPError (\d{3})", note)
    if m:
        code = int(m.group(1))
        if code == 413 or "too large" in note.lower():
            return "요청이 너무 커서 훅이 거부했어요 (HTTP 413). 첨부 이미지를 줄여 보세요."
        if 400 <= code < 500:
            return f"훅이 요청을 거부했어요 (HTTP {code}). 다시 보내도 같아서 재시도하지 않았어요."
        return f"훅 호출이 {task.get('retry_count') or 0}번 실패했어요 (HTTP {code})."
    if "hook call failed" in note:
        return f"훅 호출이 {task.get('retry_count') or 0}번 실패했어요."
    return "자동 전달이 실패해서 확인이 필요해요." if note else ""


templates.env.globals.update(dispatch_reason=dispatch_reason)


def open_question_badge(lane: str | None) -> str:
    """Header badge text: open questions of both tabs. "" = none. "9+" above 9.
    Company view counts company questions only. Personal view counts personal and unlinked ones.
    Pages with no lane count all."""
    def keep(q: dict) -> bool:
        if lane == "company":
            return q.get("lane") == "company"
        if lane == "personal":
            return q.get("lane") != "company"
        return True

    n = sum(1 for q in db.list_questions("open") if keep(q)) + sum(1 for q in db.list_owner_questions("open") if keep(q))
    return "" if n <= 0 else ("9+" if n > 9 else str(n))


templates.env.globals.update(open_question_badge=open_question_badge)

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


async def _read_uploads(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    """Read the uploads. An empty file input (no name, no bytes) is skipped. Read at most limit + 1 bytes each."""
    out = []
    for f in files:
        data = await f.read(attachments.max_bytes() + 1)
        if not f.filename and not data:
            continue
        out.append((f.filename or "", data))
    return out


def _task_page(request: Request, lane: str, task: dict, error, status_code: int = 200) -> HTMLResponse:
    return _page(request, "task.html", status_code, lane=lane, task=task, error=error, repos=repo_choices(lane),
                 files=attachments.list_for_task(task["id"]), max_count=attachments.max_count())


def _page(request: Request, name: str, status_code: int = 200, **ctx) -> HTMLResponse:
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    st = flow.state()
    idents = {a["key"]: flowsvg._ident(a["name"]) for a in st["agents"]}
    return _page(request, "home.html", lane=None, st=st, flow_svg=flowsvg.render(st), idents=idents,
                 stubs=flowsvg.stub_cards(st))


@router.get("/flow.json")
def flow_json():
    """Poll target of the home page. No bearer token. No secret, prompt, or answer text."""
    return JSONResponse(flow.state(), headers={"Cache-Control": "no-store"})


def _usage_view() -> dict | None:
    from . import usage

    return usage.view(usage.latest())


def _archive_order(rows: list[dict]) -> list[dict]:
    """Newest answer first. Migrated rows have answered_at NULL, so fall back to created_at."""
    return sorted(rows, key=lambda q: q.get("answered_at") or q.get("created_at") or "", reverse=True)


@router.get("/questions", response_class=HTMLResponse)
def questions_page(request: Request, to: str = "owner"):
    """질문함 with two parts. lucy: questions from Lara, Lucy answers by MCP. owner: questions from Lucy, the owner answers here."""
    if to not in ("lucy", "owner"):
        to = "owner"
    oq_open = db.list_owner_questions("open")
    return _page(request, "questions.html", lane=None, active="questions", to=to,
                 questions=db.list_questions("open"),
                 archive=_archive_order(db.list_questions("answered") + db.list_questions("escalated")),
                 owner_open=oq_open, owner_archive=_archive_order(db.list_owner_questions("answered")))


@router.post("/questions/owner/{qid}/answer")
def owner_answer(request: Request, qid: str, answer: str = Form("")):
    """The owner answers one question from Lucy. It goes to the archive. Lucy gets an owner_answered webhook."""
    try:
        q = db.answer_owner_question(qid, answer)
    except db.TaskError as e:
        if e.code == 404:
            raise HTTPException(status_code=404)
        return _page(request, "questions.html", status_code=e.code, lane=None, active="questions", to="owner",
                     questions=db.list_questions("open"),
                     archive=_archive_order(db.list_questions("answered") + db.list_questions("escalated")),
                     owner_open=db.list_owner_questions("open"), owner_archive=_archive_order(db.list_owner_questions("answered")),
                     error="답변이 비었거나 너무 길거나 이미 답한 질문입니다.")
    events.record("owner_answered", "ok", actor="owner", task_id=q["task_id"], repo=q["repo"], pr=q["pr"],
                  note=f"{q['title']}: {q['answer'][:150]}", notify=False)
    lucy_webhook.notify_owner_answered(q)
    return RedirectResponse("/questions?to=owner", status_code=303)


@router.get("/events", response_class=HTMLResponse)
def events_page(request: Request, task: str = ""):
    """문서함: what Lucy did and every MCP state change, by day and task. Read only."""
    days: dict[str, list[dict]] = {}
    for ev in events.list_events(task or None):
        days.setdefault(ev["day"], []).append(ev)
    return _page(request, "events.html", lane=None, active="events", days=days, task=task)


@router.get("/{lane}", response_class=HTMLResponse)
def lane_page(request: Request, lane: str, p: str = ""):
    _lane(lane)
    tasks = db.list_tasks(lane)
    # Priority tab = triage value. "" is all, "none" is tasks without triage.
    if p not in PRIORITY_TABS_KEYS:
        p = ""
    if p:
        tasks = [t for t in tasks if (t["triage"] or "none") == p]
    named = {st for sec in SECTIONS for st in sec[3]}
    groups = [(key, label, ic, [t for t in tasks if t["status"] in sts], opened)
              for key, label, ic, sts, opened in SECTIONS]
    groups.append(("other", "기타", "ellipsis", [t for t in tasks if t["status"] not in named], False))
    return _page(request, "lane.html", lane=lane, groups=groups, tab=p, usage=_usage_view() if lane == "personal" else None)


@router.get("/{lane}/new", response_class=HTMLResponse)
def new_form(request: Request, lane: str):
    _lane(lane)
    return _page(request, "new.html", lane=lane, error=None, form={}, repos=repo_choices(lane),
                 max_count=attachments.max_count())


@router.post("/{lane}/tasks")
async def create(request: Request, lane: str, title: str = Form(""), body: str = Form(""), triage: str = Form(""),
                 repo: str = Form(""), prompt: str = Form(""), timeout_min: str = Form(""), base: str = Form(""),
                 images: list[UploadFile] = File(default_factory=list)):
    _lane(lane)
    form = {"title": title, "body": body, "triage": triage, "repo": repo, "prompt": prompt,
            "timeout_min": timeout_min, "base": base}
    try:
        checked = attachments.validate_many(None, await _read_uploads(images))  # no task before every file passes
        task = db.create_task(lane, title, body, triage, repo, prompt, timeout_min, base)
        if checked:
            try:
                attachments.store(task["id"], checked)
            except Exception:
                attachments.discard_task(task["id"])
                raise
    except db.TaskError as e:
        return _page(request, "new.html", e.code, lane=lane, error=e.message, form=form, repos=repo_choices(lane),
                     max_count=attachments.max_count())
    tachikoma.kick()
    return RedirectResponse(f"/{lane}/tasks/{task['id']}", status_code=303)


@router.get("/{lane}/tasks/{task_id}", response_class=HTMLResponse)
def detail(request: Request, lane: str, task_id: str):
    _lane(lane)
    return _task_page(request, lane, _task(lane, task_id), None)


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
        return _task_page(request, lane, task, e.message, e.code)
    tachikoma.kick()
    return RedirectResponse(f"/{lane}/tasks/{task_id}", status_code=303)


@router.post("/{lane}/tasks/{task_id}/attachments")
async def add_attachments(request: Request, lane: str, task_id: str, images: list[UploadFile] = File(default_factory=list)):
    _lane(lane)
    task = _task(lane, task_id)
    try:
        items = await _read_uploads(images)
        if not items:
            raise attachments.AttachmentError("선택한 이미지가 없습니다.", 400)
        attachments.add_many(task_id, items)
    except db.TaskError as e:
        return _task_page(request, lane, task, e.message, e.code)
    return RedirectResponse(f"/{lane}/tasks/{task_id}", status_code=303)


@router.post("/{lane}/tasks/{task_id}/attachments/{att_id}/delete")
def delete_attachment(lane: str, task_id: str, att_id: str):
    _lane(lane)
    _task(lane, task_id)
    try:
        attachments.delete(task_id, att_id)
    except db.TaskError:
        raise HTTPException(status_code=404)
    return RedirectResponse(f"/{lane}/tasks/{task_id}", status_code=303)


@router.get("/{lane}/tasks/{task_id}/attachments/{att_id}")
def show_attachment(lane: str, task_id: str, att_id: str):
    _lane(lane)
    _task(lane, task_id)
    att = attachments.get(att_id)
    data = attachments.read_bytes(att) if att and att["task_id"] == task_id else None
    if att is None or data is None:
        raise HTTPException(status_code=404)
    return Response(content=data, media_type=att["mime"], headers={"X-Content-Type-Options": "nosniff"})


@router.post("/{lane}/tasks/{task_id}/approve")
def approve(request: Request, lane: str, task_id: str):
    _lane(lane)
    task = _task(lane, task_id)
    try:
        db.approve_task(task_id)
    except db.TaskError as e:
        return _task_page(request, lane, task, "기획서 승인은 준비 상태에서만 할 수 있습니다.", e.code)
    tachikoma.kick()
    return RedirectResponse(f"/{lane}/tasks/{task_id}", status_code=303)


_CLOSE_NOTE = {"done": "완료", "closed": "종료", "new": "다시 열기"}


@router.post("/{lane}/tasks/{task_id}/status")
def change_status(request: Request, lane: str, task_id: str, status: str = Form("")):
    """Owner closes (done, closed) or reopens (new) a task. One 문서함 entry. A running job is not stopped."""
    _lane(lane)
    task = _task(lane, task_id)
    if status not in db.CLOSE_TARGETS:
        return _task_page(request, lane, task, "상태는 완료, 종료, 다시 열기만 고를 수 있습니다.", 400)
    try:
        new, before = db.set_task_status(task_id, status)
    except db.TaskError as e:
        return _task_page(request, lane, task, e.message, e.code)
    events.record("task_closed", "info", actor="owner", task_id=task_id, repo=new["repo"],
                  note=f"{_CLOSE_NOTE[status]}: {before} -> {new['status']} · {new['title']}", notify=False)
    tachikoma.kick()
    return RedirectResponse(f"/{lane}", status_code=303)
