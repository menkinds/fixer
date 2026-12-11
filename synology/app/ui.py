"""Server-rendered web UI (Korean). No login. Cloudflare Access sits in front later.

Every route has the lane in the URL. A route never reads or writes another lane.
"""

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from . import attachments, automerge, db, events, flow, flowsvg, hermes_status, lucy_webhook, paging, repo_pick, tachikoma
from .config import load_settings
from .icons import NAV_ICONS, icon
from .logging_setup import get_logger

templates = Jinja2Templates(directory=str(Path(__file__).with_name("templates")))
templates.env.globals["icon"] = icon
templates.env.globals["NAV_ICONS"] = NAV_ICONS
log = get_logger("fixer.ui")


def kst(ts: str | None, fmt: str = "%m-%d %H:%M KST") -> str:
    """UTC ISO time as `MM-DD HH:MM KST`. Empty text when the value is bad."""
    dt = db.parse_ts(ts)
    if dt is None:
        return ""
    return dt.astimezone(timezone(timedelta(hours=9))).strftime(fmt)


def when_kst(value, now: datetime | None = None) -> dict:
    """Show an epoch (int or float, also as text) or an ISO time as `12/10 21:05 KST`.

    Return {"text", "iso", "rel"}. A bad value gives text `—` and empty iso and rel."""
    iso = hermes_status.to_iso(value)
    text = kst(iso, "%m/%d %H:%M KST") if iso else ""
    if not text:
        return {"text": "—", "iso": "", "rel": ""}
    dt = db.parse_ts(iso)
    secs = int(((now or datetime.now(timezone.utc)) - dt).total_seconds())
    if secs < 0:
        rel = "방금"
    elif secs < 90:
        rel = "방금"
    elif secs < 3600:
        rel = f"{secs // 60}분 전"
    elif secs < 86400:
        rel = f"{secs // 3600}시간 전"
    else:
        rel = f"{secs // 86400}일 전"
    return {"text": text, "iso": iso, "rel": rel}


templates.env.filters["kst"] = kst
templates.env.filters["when_kst"] = when_kst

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
    ("trouble", "상위 전달·실패", "triangle-alert", ("escalated", "failed"), True),
    ("held", "보류", "pause", ("held",), False),
    ("finished", "완료·종료", "check", ("done", "closed"), False),
    ("archived", "보관", "archive", ("archived",), False),
]

# Priority (send order) is not triage (if and when). Stored values: top, normal, low.
PRIORITY_CHOICES = [("top", "최우선"), ("normal", "보통"), ("low", "낮음")]
PRIORITY_LABEL = dict(PRIORITY_CHOICES)
PRIORITY_ICON = {"top": "flame", "low": "arrow-down"}
# These tabs filter by triage. The tab label is "분류" (same as the create form), not "우선순위".
PRIORITY_TABS = [("", "전체"), ("now", "바로"), ("later", "나중"), ("prep", "준비 필요"), ("none", "미정")]
PRIORITY_TABS_KEYS = {k for k, _ in PRIORITY_TABS}

def inbox_url(l: str = "", p: str = "", pri: str = "", sort: str = "") -> str:
    """Inbox link that keeps the lane, triage tab, priority filter and sort. Page numbers are dropped on purpose."""
    q = [(k, v) for k, v in (("l", l), ("p", p), ("pri", pri), ("sort", sort)) if v]
    return "/inbox" + ("?" + urlencode(q) if q else "")


templates.env.globals.update(PRIORITY_TABS=PRIORITY_TABS, PRIORITY_CHOICES=PRIORITY_CHOICES,
                             PRIORITY_LABEL=PRIORITY_LABEL, PRIORITY_ICON=PRIORITY_ICON, inbox_url=inbox_url)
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
            why = re.search(r"HTTPError \d{3} \((.+?)\)(?: \[|$)", note)
            reason = f" 이유: {why.group(1)}" if why else ""
            return f"훅이 요청을 거부했어요 (HTTP {code}).{reason} 다시 보내도 같아서 재시도하지 않았어요."
        return f"훅 호출이 {task.get('retry_count') or 0}번 실패했어요 (HTTP {code})."
    if "hook call failed" in note:
        return f"훅 호출이 {task.get('retry_count') or 0}번 실패했어요."
    return "자동 전달이 실패해서 확인이 필요해요." if note else ""


templates.env.globals.update(dispatch_reason=dispatch_reason)

WAIT_STAGE = {"running": "실행 중", "ci_wait": "PR CI 기다리는 중", "deploy_wait": "배포 기다리는 중",
              "mainci_wait": "병합 뒤 main CI 기다리는 중", "review": "PR 확인 기다리는 중(루시·주인)"}


def minutes_left(until: str) -> int:
    t = db.parse_ts(until)
    if t is None:
        return 0
    return max(0, int((t - db.parse_ts(db._now())).total_seconds() // 60))  # type: ignore[operator]


templates.env.globals.update(WAIT_STAGE=WAIT_STAGE, minutes_left=minutes_left)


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
    if lane == "personal":  # the GitHub token is the owner's own account
        found += automerge.github.list_repos()
    return sorted(dict.fromkeys(found))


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
    rp = request.query_params.get("rp", "")
    revs, info = db.list_revisions(task["id"], rp)
    rpg = paging.build(request, "rp", rp, info["total"])
    return _page(request, "task.html", status_code, lane=lane, task=task, error=error, repos=repo_choices(lane),
                 pipeline=automerge.get_row(task["id"]),
                 wait=automerge.repo_wait(task) if task.get("dispatch_status") == "waiting_repo" else None,
                 now_utc=db._now(),
                 can_approve_merge=automerge.can_approve(task, automerge.get_row(task["id"])), revisions=revs, rpg=rpg,
                 files=attachments.list_for_task(task["id"]), max_count=attachments.max_count(),
                 links=db.task_links(task["id"]))


def _page(request: Request, name: str, status_code: int = 200, **ctx) -> HTMLResponse:
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    st = flow.state()
    idents = {a["key"]: flowsvg._ident(a["name"]) for a in st["agents"]}
    return _page(request, "home.html", lane=None, st=st, flow_svg=flowsvg.render(st), idents=idents,
                 fresh_none=flow.FRESH_NONE)


@router.get("/flow.json")
def flow_json():
    """Poll target of the home page. No bearer token. No secret, prompt, or answer text."""
    return JSONResponse(flow.state(), headers={"Cache-Control": "no-store"})


def _usage_view() -> dict | None:
    from . import usage

    return usage.view(usage.latest())


def _questions_ctx(request: Request, to: str) -> dict:
    """Context of 질문함. Lists are sliced in SQL, 100 per page (?page=N). ?view=archive shows answered and withdrawn ones.
    Tab hermes: questions Hermes answered (always the archive list). Tab lucy: the ones Lucy answers."""
    q = request.query_params
    hermes, owner = to == "hermes", to == "owner"
    archive_view = hermes or q.get("view") == "archive"
    open_st = ("open",)
    if hermes:
        statuses, extra = ("answered",), {"by_hermes": True}
    elif owner:
        statuses, extra = ("answered", "withdrawn"), {}
    else:
        statuses, extra = ("answered", "escalated"), {"by_hermes": False}
    count = db.count_owner_questions if owner else db.count_questions
    page = db.page_owner_questions if owner else db.page_questions
    arch_n = count(statuses, **extra)
    open_n = arch_n if hermes else count(open_st)
    pg = paging.build(request, "page", q.get("page"), arch_n if archive_view else open_n)
    rows, _ = page(statuses if archive_view else open_st, pg["page"], **extra)
    return dict(lane=None, active="questions", to=to, archive_view=archive_view, rows=rows, pg=pg,
                archive_count=arch_n,
                open_count=db.count_questions(open_st),
                owner_open_count=db.count_owner_questions(open_st),
                hermes_count=db.count_questions(("answered",), by_hermes=True))


@router.get("/questions", response_class=HTMLResponse)
def questions_page(request: Request, to: str = "owner"):
    """질문함 with two parts. lucy: questions from Lara, Lucy answers by MCP. owner: questions from Lucy, the owner answers here."""
    if to not in ("hermes", "lucy", "owner"):
        to = "owner"
    return _page(request, "questions.html", **_questions_ctx(request, to))


@router.post("/questions/owner/{qid}/answer")
def owner_answer(request: Request, qid: str, answer: str = Form("")):
    """The owner answers one question from Lucy. It goes to the archive. Lucy gets an owner_answered webhook."""
    try:
        q = db.answer_owner_question(qid, answer)
    except db.TaskError as e:
        if e.code == 404:
            raise HTTPException(status_code=404)
        return _page(request, "questions.html", status_code=e.code, error="답변이 비었거나 너무 길거나 이미 답한 질문입니다.",
                     **_questions_ctx(request, "owner"))
    events.record("owner_answered", "ok", actor="owner", task_id=q["task_id"], repo=q["repo"], pr=q["pr"],
                  note=f"{q['title']}: {q['answer'][:150]}", notify=False)
    lucy_webhook.notify_owner_answered(q)
    return RedirectResponse("/questions?to=owner", status_code=303)


@router.post("/questions/lucy/{qid}/answer")
def owner_answers_lucy(request: Request, qid: str, answer: str = Form(""), action: str = Form("close")):
    """The owner answers a question meant for Lucy (when Lucy is out). close: answer and close.
    follow_up: a hook job question gets the answer and its job continues on the same branch."""
    from . import tachikoma

    answer = answer.strip()
    if action not in ("close", "follow_up") or len(answer) > 5000 or (action == "follow_up" and not answer):
        raise HTTPException(status_code=400, detail="bad answer or action")
    q = db.get_question(qid)
    if q is None:
        raise HTTPException(status_code=404)
    if q["status"] != "open":
        raise HTTPException(status_code=409, detail="question is not open")
    text = f"(용용 답변) {answer}" if answer else "(용용이 닫음)"
    try:
        if action == "follow_up":
            tachikoma.send_follow_up(qid, text)
        else:
            db.close_question(qid, text)
    except db.TaskError as e:
        raise HTTPException(status_code=e.code, detail=e.message)
    events.record("owner_answered", "ok", actor="owner", task_id=q["task_id"], repo=q["repo"], pr=q["pr"],
                  note=f"{q['text'][:100]}: {text[:150]}", notify=False)
    return RedirectResponse("/questions?to=lucy", status_code=303)


@router.get("/hermes", response_class=HTMLResponse)
def hermes_page(request: Request):
    """Hermes status (read only): health from the API server, recent sessions when a key is set."""
    return _page(request, "hermes.html", lane=None, active="hermes", h=hermes_status.fetch())


@router.get("/usage", response_class=HTMLResponse)
def usage_page(request: Request, range: str = "7"):
    """Usage trend: Lara hook windows and Lucy/Motoko self-reports, with axes, resets and spikes."""
    from . import usage

    key = range if range in usage.RANGES else "7"
    days = usage.RANGES[key]
    pts = usage.series(days)
    return _page(request, "usage.html", lane=None, active="usage", range=key, ranges=list(usage.RANGES),
                 chart=usage.chart_model(days), peaks=usage.daily_peaks(pts), now=usage.view(usage.latest()),
                 lucy=db.latest_agent_usage("lucy"))


@router.get("/repos", response_class=HTMLResponse)
def repos_page(request: Request):
    """Per-repo auto merge settings. 100 per page (?page=N)."""
    total = len(automerge.known_repos())
    pg = paging.build(request, "page", request.query_params.get("page"), total)
    rows, _ = automerge.page_policies(pg["page"])
    return _page(request, "repos.html", lane=None, active="repos", rows=rows, pg=pg,
                 github_on=automerge.github.enabled(), runner_on=automerge.nas_runner.enabled())


@router.post("/repos")
def repos_save(request: Request, repo: str = Form(""), auto_merge: str = Form(""), deploy_task: str = Form(""),
               ci_mode: str = Form("auto"), page: str = Form("")):
    try:
        automerge.set_policy(repo, auto_merge == "1", deploy_task, ci_mode)
    except db.TaskError as e:
        raise HTTPException(status_code=e.code, detail=e.message)
    return RedirectResponse("/repos" + (f"?page={paging.parse_page(page)}" if paging.parse_page(page) > 1 else ""),
                            status_code=303)


@router.get("/events", response_class=HTMLResponse)
def events_page(request: Request, task: str = "", tag: str = ""):
    """문서함: what Lucy did and every MCP state change, by day and task. Read only. 100 per page, newest first (?page=N)."""
    pg = paging.build(request, "page", request.query_params.get("page"), events.count_events(task or None, tag or None))
    days: dict[str, list[dict]] = {}
    for ev in events.list_events(task or None, pg["limit"], pg["offset"], tag or None):
        days.setdefault(ev["day"], []).append(ev)
    return _page(request, "events.html", lane=None, active="events", days=days, task=task, tag=tag, pg=pg)


def _inbox_page(request: Request, lane: str | None, p: str, pri: str = "", sort: str = ""):
    """Shared list page. `lane` None = personal and company merged. Each section is sliced in SQL, 100 per page."""
    # Priority tab = triage value. "" is all, "none" is tasks without triage.
    if p not in PRIORITY_TABS_KEYS:
        p = ""
    if pri not in db.PRIORITIES:
        pri = ""
    sort = sort if sort == "priority" else ""
    named = tuple(st for sec in SECTIONS for st in sec[3])
    specs = [(key, label, ic, sts, None, opened) for key, label, ic, sts, opened in SECTIONS]
    specs.append(("other", "기타", "ellipsis", None, named, False))
    groups = []
    for key, label, ic, sts, excl, opened in specs:
        pname = f"page_{key}"
        raw = request.query_params.get(pname)
        items, info = db.page_tasks(lane, sts, excl or (), p, raw, pri, sort)
        pg = paging.build(request, pname, raw, info["total"])
        groups.append((key, label, ic, items, opened or raw is not None, pg))
    return _page(request, "lane.html", lane=lane, active="inbox", groups=groups, tab=p, pri=pri, sort=sort,
                 usage=_usage_view() if lane in (None, "personal") else None)


@router.get("/inbox", response_class=HTMLResponse)
def inbox_page(request: Request, l: str = "", p: str = "", pri: str = "", sort: str = ""):
    """The one inbox. `l` picks personal or company. Empty = both lanes merged."""
    return _inbox_page(request, l if l in db.LANES else None, p, pri, sort)


@router.get("/{lane}", response_class=HTMLResponse)
def lane_page(request: Request, lane: str, p: str = "", pri: str = "", sort: str = ""):
    """Lane list (kept for old links). Same page as /inbox?l=<lane>."""
    _lane(lane)
    return _inbox_page(request, lane, p, pri, sort)


@router.get("/{lane}/new", response_class=HTMLResponse)
def new_form(request: Request, lane: str):
    _lane(lane)
    return _page(request, "new.html", lane=lane, error=None, form={}, repos=repo_choices(lane),
                 max_count=attachments.max_count())


@router.post("/{lane}/tasks")
async def create(request: Request, lane: str, title: str = Form(""), body: str = Form(""), triage: str = Form(""),
                 priority: str = Form(""), repo: list[str] = Form(default_factory=list), prompt: str = Form(""), timeout_min: str = Form(""),
                 base: str = Form(""), images: list[UploadFile] = File(default_factory=list)):
    """One task. Several chosen repositories: the first is the main repo, the rest are changed in the same job."""
    _lane(lane)
    typed = repo[-1].strip() if repo and repo[-1].strip() not in repo[:-1] else ""
    repos = list(dict.fromkeys(r.strip() for r in repo if r.strip()))
    form = {"title": title, "body": body, "triage": triage, "priority": priority, "repos": [r for r in repos if r != typed],
            "repo_typed": typed, "prompt": prompt, "timeout_min": timeout_min, "base": base}
    try:
        checked = attachments.validate_many(None, await _read_uploads(images))  # no task before every file passes
        if not repos:  # no repo chosen: Hermes picks one from the known repos
            picked = repo_pick.pick(lambda: repo_choices(lane), title, body, prompt)
            repos = [picked] if picked else []
        task = db.create_task(lane, title, body, triage, repos[0] if repos else None, prompt, timeout_min, base,
                              extra_repos=repos[1:], priority=priority)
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
    return RedirectResponse(f"/{lane}", status_code=303)


@router.get("/{lane}/tasks/{task_id}", response_class=HTMLResponse)
def detail(request: Request, lane: str, task_id: str):
    _lane(lane)
    return _task_page(request, lane, _task(lane, task_id), None)


@router.post("/{lane}/tasks/{task_id}")
def edit(request: Request, lane: str, task_id: str,
         title: str = Form(""), body: str = Form(""), triage: str = Form(""), repo: str = Form(""),
         prompt: str = Form(""), timeout_min: str = Form(""), base: str = Form(""),
         extra_repos: str | None = Form(None), priority: str | None = Form(None)):
    _lane(lane)
    _task(lane, task_id)
    if priority is not None and priority not in db.PRIORITIES:
        return _task_page(request, lane, _task(lane, task_id), "우선순위는 최우선, 보통, 낮음만 고를 수 있습니다.", 400)
    fields = {"title": title, "body": body, "triage": triage, "repo": repo, "prompt": prompt,
              "timeout_min": timeout_min, "base": base}
    if extra_repos is not None:
        fields["extra_repos"] = extra_repos
    if priority is not None:
        fields["priority"] = priority
    try:
        if not repo.strip() and not _task(lane, task_id)["repo"]:  # still no repo: Hermes picks one
            fields["repo"] = repo_pick.pick(lambda: repo_choices(lane), title, body, prompt) or ""
        db.update_task(task_id, fields)
    except db.TaskError as e:
        task = {**_task(lane, task_id), **fields}
        return _task_page(request, lane, task, e.message, e.code)
    tachikoma.kick()
    return RedirectResponse(f"/{lane}", status_code=303)


@router.post("/{lane}/tasks/{task_id}/priority")
def set_priority(request: Request, lane: str, task_id: str, priority: str = Form(""), next: str = Form("")):
    """Change only the priority. It does not read or write the body, prompt or triage."""
    _lane(lane)
    task = _task(lane, task_id)
    if priority not in db.PRIORITIES:  # an empty value is not a valid choice here
        return _task_page(request, lane, task, "우선순위는 최우선, 보통, 낮음만 고를 수 있습니다.", 400)
    try:
        db.update_task(task_id, {"priority": priority})
    except db.TaskError as e:
        return _task_page(request, lane, task, e.message, e.code)
    tachikoma.kick()
    # Go back to where the owner was. Only a local path is accepted (no open redirect).
    dest = next if next.startswith("/") and not next.startswith("//") and "\\" not in next else f"/{lane}/tasks/{task_id}"
    return RedirectResponse(dest, status_code=303)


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


@router.post("/{lane}/tasks/{task_id}/approve-merge")
def approve_merge(request: Request, lane: str, task_id: str):
    """Owner merges a PR the auto merge rules held back. Deploy and main CI follow as usual."""
    _lane(lane)
    task = _task(lane, task_id)
    ok, msg = automerge.approve_merge(task_id)
    if not ok:
        return _task_page(request, lane, task, msg, 409)
    return RedirectResponse(f"/{lane}/tasks/{task_id}", status_code=303)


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


@router.post("/{lane}/tasks/{task_id}/recheck")
def recheck(request: Request, lane: str, task_id: str):
    """Owner asks to check the repo lock now instead of waiting for the next tick. It never skips the lock."""
    _lane(lane)
    task = _task(lane, task_id)
    try:
        automerge.recheck(task)
    except Exception as e:  # noqa: BLE001 - show the page again; the tick loop keeps trying
        log.warning("recheck failed: %s", type(e).__name__)
    return RedirectResponse(f"/{lane}/tasks/{task_id}", status_code=303)


@router.post("/{lane}/tasks/{task_id}/resend")
def resend(request: Request, lane: str, task_id: str):
    """Owner sends a failed or escalated task again. The dispatcher does the actual send."""
    _lane(lane)
    task = _task(lane, task_id)
    try:
        new, before = db.resend_task(task_id)
    except db.TaskError as e:
        return _task_page(request, lane, task, e.message, e.code)
    events.record("other", "info", actor="owner", task_id=task_id, repo=new["repo"],
                  note=f"다시 보내기: {before} -> {new['status']} · {new['title']}", notify=False)
    tachikoma.kick()
    return RedirectResponse(f"/{lane}/tasks/{task_id}", status_code=303)
