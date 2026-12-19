"""Server-rendered web UI (Korean). No login. Cloudflare Access sits in front later.

Every route has the lane in the URL. A route never reads or writes another lane.
"""

import re
import time
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from . import agents as agents_mod
from . import oauth
from . import mcp as mcp_mod
from . import attachments, automerge, chat as chat_mod, db, events, flow, flowsvg, hermes_status, lucy_webhook, muse_status, paging, repo_pick, tachikoma
from .config import load_settings
from . import avatars as avatars_mod
from .avatars import avatar_url
from .icons import NAV_ICONS, icon
from .logging_setup import get_logger

templates = Jinja2Templates(directory=str(Path(__file__).with_name("templates")))
templates.env.globals["icon"] = icon
templates.env.globals["avatar_url"] = avatar_url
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
    ("owner", "주인 결정", "user-round-check", (), False),  # open owner-only tasks, picked by the owner flag, not by status
    ("held", "보류", "pause", ("held",), False),
    ("finished", "완료·종료", "check", ("done", "closed"), False),
    ("archived", "보관", "archive", ("archived",), False),
]

# Sections that open by default (first non-empty one only), and the top summary bar.
WORK_KEYS = ("inbox", "answer", "ready", "active", "trouble")
SUMMARY = [
    ("진행중", "play", ("active",)),
    ("대기", "clock", ("inbox", "answer", "ready")),
    ("상위 전달·실패", "triangle-alert", ("trouble",)),
    ("주인 결정", "user-round-check", ("owner",)),
    ("보류", "pause", ("held",)),
    ("완료·종료", "check", ("finished",)),
]

# Priority (send order) is not triage (if and when). Stored values: top, normal, low.
PRIORITY_CHOICES = [("top", "최우선"), ("normal", "보통"), ("low", "낮음")]
PRIORITY_LABEL = dict(PRIORITY_CHOICES)
PRIORITY_ICON = {"top": "flame", "low": "arrow-down"}
# These tabs filter by triage. The tab label is "분류" (same as the create form), not "우선순위".
PRIORITY_TABS = [("", "전체"), ("now", "바로"), ("later", "나중"), ("prep", "준비 필요"), ("none", "미정")]
PRIORITY_TABS_KEYS = {k for k, _ in PRIORITY_TABS}

def inbox_url(l: str = "", p: str = "", pri: str = "", sort: str = "", q: str = "", repo: str = "") -> str:
    """Inbox link that keeps the lane, triage tab, priority filter, sort, search text and repo. Page numbers are dropped on purpose."""
    args = [(k, v) for k, v in (("l", l), ("p", p), ("pri", pri), ("sort", sort), ("q", q), ("repo", repo)) if v]
    return "/inbox" + ("?" + urlencode(args) if args else "")


def _safe_next(value: str | None, default: str) -> str:
    """A local path only (starts with one "/", no backslash). Anything else gives `default`."""
    v = value or ""
    return v if v.startswith("/") and not v.startswith("//") and "\\" not in v else default


# Fixed message codes shown after an action. Free text from the URL is never printed.
MSG_TEXT = {"saved": "저장했습니다.", "done": "완료로 바꿨습니다.", "closed": "종료했습니다.", "reopened": "다시 열었습니다.",
            "resent": "다시 보냈습니다.", "settings-saved": "설정을 저장했습니다. 바로 적용됩니다.",
            "settings-reset": "저장된 값을 지웠습니다. env/기본값으로 돌아갑니다.", "approved": "승인했습니다.",
            "recheck_sent": "다시 확인했습니다. 앞 작업이 풀려 이 작업을 지금 보냈습니다.",
            "recheck_failed": "확인하지 못했습니다(GitHub 응답 오류 등). 다음 확인 때 다시 시도합니다."}


def _back(next_value: str | None, default: str, msg: str = "") -> str:
    """Redirect target: `next` when it is safe (with `msg` added, an old msg replaced), else `default` as it is."""
    dest = _safe_next(next_value, "")
    if not dest:
        return default
    if not msg:
        return dest
    parts = urlsplit(dest)
    args = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "msg"] + [("msg", msg)]
    return urlunsplit(("", "", parts.path, urlencode(args), ""))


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
    n = db.count_open_badge(lane)
    return "" if n <= 0 else ("9+" if n > 9 else str(n))


def open_question_count(lane: str | None) -> int:
    return max(0, db.count_open_badge(lane))


templates.env.globals.update(open_question_badge=open_question_badge, open_question_count=open_question_count)

router = APIRouter()

class Refused(HTTPException):
    """A refused request. The error page shows a fixed sentence, never the detail."""

    def __init__(self, status_code: int = 403, page_message: str = "잘못된 요청입니다."):
        super().__init__(status_code=status_code, detail="forbidden")
        self.page_message = page_message


def require_same_origin(request: Request) -> None:
    """Dependency for browser form POSTs: refuse another site. No Origin and no Sec-Fetch-Site stays allowed."""
    if not oauth.same_origin(request) or request.headers.get("sec-fetch-site", "").strip().lower() == "cross-site":
        raise Refused()


_SAME_SITE = [Depends(require_same_origin)]


def _lane(lane: str) -> str:
    if lane not in db.LANES:
        raise HTTPException(status_code=404)
    return lane


def _here(request: Request) -> str:
    """Current path and query, for a `next` value."""
    args = [(k, v) for k, v in request.query_params.multi_items() if k != "msg"]  # a shown message is not repeated
    return request.url.path + ("?" + urlencode(args) if args else "")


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
    found += db.task_repos(lane)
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


def _held(task: dict) -> str:
    """Why a task marked waiting_repo is not sent although nothing holds its repo now (its note is old)."""
    if task["retry_count"] >= db.MAX_SENDS:
        return f"보내기를 {db.MAX_SENDS}번 실패해 멈췄습니다. '다시 보내기'로 처음부터 보내세요."
    due = db.parse_ts(task.get("next_attempt_at"))
    if due is not None and due > db.parse_ts(db._now()):
        return f"실패한 뒤 잠시 쉬는 중입니다. {kst(task['next_attempt_at'])}에 다시 보냅니다."
    if not db.is_eligible(task):
        return "보낼 수 있는 상태가 아닙니다(승인 또는 분류 '지금'이 필요합니다)."
    settings = load_settings()
    running = sum(1 for t in db.list_tasks(task["lane"]) if t["status"] == "running")
    if running >= settings.max_concurrent:
        return f"같은 칸에서 이미 {running}개가 실행 중이라 자리가 나면 보냅니다."
    return "곧 보냅니다(15초마다 확인합니다)."


def _task_page(request: Request, lane: str, task: dict, error, status_code: int = 200, conflict: dict | None = None,
               form_rev: str | None = None) -> HTMLResponse:
    rp = request.query_params.get("rp", "")
    revs, info = db.list_revisions(task["id"], rp)
    rpg = paging.build(request, "rp", rp, info["total"])
    wait = automerge.repo_wait(task) if task.get("dispatch_status") == "waiting_repo" else None
    held = _held(task) if task.get("dispatch_status") == "waiting_repo" and not wait else None
    extra = {}
    code = request.query_params.get("msg", "")
    if code == "recheck_wait" and wait:
        until = f" · 늦어도 {kst(wait['until'])}" if wait.get("until") else " · 시간 제한 없음(PR을 병합하거나 닫아야 풀립니다)"
        extra["msg_text"] = (f"다시 확인했습니다. 아직 기다립니다: {wait['title'][:60]} · "
                             f"{WAIT_STAGE.get(wait['stage'], wait['stage'])}{until}")
    elif code == "recheck_held" and held:
        extra["msg_text"] = f"다시 확인했습니다. 앞 작업은 풀렸지만 아직 보내지 않았습니다. {held}"
    elif code in ("recheck_wait", "recheck_held"):
        extra["msg_text"] = MSG_TEXT["recheck_sent"] if task.get("dispatch_status") != "waiting_repo" else "다시 확인했습니다."
    return _page(request, "task.html", status_code, **extra, lane=lane, task=task, error=error, repos=repo_choices(lane),
                 pipeline=automerge.get_row(task["id"]),
                 wait=wait,
                 held=held,
                 now_utc=db._now(), fix_skip=automerge.fix_skip(task),
                 can_approve_merge=automerge.can_approve(task, automerge.get_row(task["id"])), revisions=revs, rpg=rpg,
                 next=_safe_next(request.query_params.get("next"), ""), files=attachments.list_for_task(task["id"]), max_count=attachments.max_count(),
                 links=db.task_links(task["id"]), conflict=conflict, form_rev=form_rev,
                 stored_repo=(db.get_task(task["id"]) or {}).get("repo"))


ERROR_TEXT = {
    400: "요청을 처리하지 못했습니다.",
    403: "허용되지 않은 요청입니다.",
    404: "찾는 화면이나 작업이 없습니다. 지워졌거나 주소가 틀렸을 수 있어요.",
    409: "다른 곳에서 먼저 바뀌었습니다. 새로고침하고 다시 해 주세요.",
    422: "요청을 처리하지 못했습니다.",
    500: "서버에서 문제가 생겼습니다. 잠시 뒤 다시 해 보세요.",
}
_NON_UI = ("/api", "/mcp", "/oauth", "/.well-known", "/agent-pending", "/hook", "/health", "/flow.json", "/sw.js", "/static")


def wants_error_page(request: Request) -> bool:
    """Browsers on UI paths get the HTML error page. Everything else keeps its JSON/plain answer."""
    path = request.url.path
    if any(path == p or path.startswith(p + "/") for p in _NON_UI):
        return False
    return "text/html" in request.headers.get("accept", "")


def _back_link(request: Request) -> str:
    ref = request.headers.get("referer", "")
    if ref.startswith("/"):
        path = ref
    else:
        parts = urlsplit(ref)
        path = parts.path + ("?" + parts.query if parts.query else "") if ref and parts.netloc == request.headers.get("host") else ""
    return path if path.startswith("/") and not path.startswith("//") else ""


def error_page(request: Request, status_code: int, message: str | None = None) -> HTMLResponse:
    """Fixed sentence per status. Never an exception text, traceback or path."""
    code = status_code if status_code in ERROR_TEXT else (400 if status_code < 500 else 500)
    return _page(request, "error.html", status_code, code=status_code, message=message or ERROR_TEXT[code],
                 back=_back_link(request))


def _page(request: Request, name: str, status_code: int = 200, **ctx) -> HTMLResponse:
    ctx.setdefault("msg_text", MSG_TEXT.get(request.query_params.get("msg", ""), ""))
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    st = flow.state()
    idents = {a["key"]: flowsvg._ident(a["name"]) for a in st["agents"]}
    personal, company = flowsvg.agent_groups(st)
    in_company = {i for i, _, _ in company}
    lane_of = {k: ("회사" if i in in_company else "운영" if i in flowsvg.LEADERSHIP else "개인") for k, i in idents.items()}
    role_of = {i: r for i, _, r in [*personal, *company]} | {k: p for k, _, p, _g in flow.FALLBACK}
    roles = {a["key"]: ("" if role_of.get(idents[a["key"]], "") == a["profile_summary"] else role_of.get(idents[a["key"]], ""))
             for a in st["agents"]}
    return _page(request, "home.html", lane=None, st=st, flow_svg=flowsvg.render(st), idents=idents, lane_of=lane_of, roles=roles,
                 stubs=flowsvg.stub_cards(st), fresh_none=flow.FRESH_NONE)


@router.get("/badge.json")
def badge_json(lane: str = ""):
    """Header badge for the live script. Counts only: no question text, no ids."""
    n = open_question_count(lane if lane in ("personal", "company") else None)
    return JSONResponse({"questions": open_question_badge(lane if lane in ("personal", "company") else None), "n": n},
                        headers={"Cache-Control": "no-store"})


@router.get("/flow.json")
def flow_json():
    """Poll target of the home page. No bearer token. No secret, prompt, or answer text."""
    return JSONResponse(flow.state(), headers={"Cache-Control": "no-store"})


def _company_usage_view() -> dict:
    """Company lane only: Motoko's own report. Never reads personal (Lara) data."""
    s = db.latest_agent_usage("motoko")
    if not s or s.get("percent_used") is None:
        return {"text": "회사 사용량 기록 없음"}
    pct = s["percent_used"]
    note = f" · {s['plan_note']}" if s.get("plan_note") else ""
    return {"text": f"회사 사용량 {pct:g}%{note}"}


def _usage_view() -> dict | None:
    from . import usage

    return usage.view(usage.latest())


QTAB_SHORT = {"hermes": "에르메스", "muse": "미우", "lucy": "루시", "kiwi": "키위", "owner": "용용"}
QTAB_NAMES = {"hermes": "에르메스가 답할 질문", "muse": "미우(뮤즈)가 답할 질문", "lucy": "루시가 답할 질문", "kiwi": "키위가 답할 질문", "owner": "용용이 답할 질문"}


QLEVELS = {"lucy": "루시", "hermes": "에르메스", "muse": "뮤즈", "kiwi": "키위", "all": "전체"}


def _qfilter(to: str, archive: bool, level: str | None = None):
    """The one filter of a 질문함 tab. Return (count, page): both use the same statuses and flags.
    Every tab has an open list and an archive (?view=archive). The tab count and the list come from this function only."""
    if to in ("hermes", "muse", "kiwi"):  # each first-line box: open = at that level, archive = closed while that level held it
        statuses, extra = (("answered",), {"level": to}) if archive else (("open",), {"level": to})
    elif not archive:
        statuses, extra = ("open",), ({"level": level or "lucy"} if to == "lucy" else {})  # lucy tab: lucy level unless filtered
    elif to == "owner":
        statuses, extra = ("answered", "withdrawn"), {}
    else:  # Lucy archive: closed at the Lucy level (Hermes and Muse have their own archive)
        statuses, extra = ("answered", "escalated"), {"level": "lucy"}
    count = db.count_owner_questions if to == "owner" else db.count_questions
    page = db.page_owner_questions if to == "owner" else db.page_questions
    if to == "owner" and not archive:  # the open list also holds owner-only tasks
        return db.count_owner_inbox, db.page_owner_inbox
    return (lambda: count(statuses, **extra)), (lambda n: page(statuses, n, **extra))


def _questions_ctx(request: Request, to: str) -> dict:
    """Context of 질문함. Lists are sliced in SQL, 100 per page (?page=N). ?view=archive shows answered and withdrawn ones.
    Each tab count comes from `_qfilter`, the same filter as the list of that tab, in the current view."""
    q = request.query_params
    archive_view = q.get("view") == "archive"
    counts = {t: _qfilter(t, archive_view)[0]() for t in QTAB_NAMES}
    level = q.get("level") if q.get("level") in QLEVELS else "lucy"
    count, page = _qfilter(to, archive_view, level)
    pg = paging.build(request, "page", q.get("page"), count())
    rows, _ = page(pg["page"])
    tabs = [dict(key=t, name=QTAB_NAMES[t], short=QTAB_SHORT[t], count=counts[t], label=f"{QTAB_NAMES[t]} ({counts[t]})",
                 href=f"/questions?to={t}" + ("&view=archive" if archive_view else ""))
            for t in QTAB_NAMES]
    levels = [dict(key=k, name=n, active=k == level, href=f"/questions?to=lucy&level={k}",
                   count=db.count_questions(("open",), level=None if k == "all" else k)) for k, n in QLEVELS.items()]
    return dict(lane=None, active="questions", to=to, m=muse_status.view() if to == "muse" else None, archive_view=archive_view, rows=rows, pg=pg, tabs=tabs,
                levels=levels if to == "lucy" and not archive_view else None, level=level,
                archive_count=_qfilter(to, True)[0]())


@router.get("/questions", response_class=HTMLResponse)
def questions_page(request: Request, to: str = "owner"):
    """질문함 with two parts. lucy: questions from Lara, Lucy answers by MCP. owner: questions from Lucy, the owner answers here."""
    if to not in ("hermes", "muse", "lucy", "kiwi", "owner"):
        to = "owner"
    return _page(request, "questions.html", **_questions_ctx(request, to))


@router.post("/questions/owner/{qid}/answer", dependencies=_SAME_SITE)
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


@router.post("/questions/owner-task/{task_id}/answer", dependencies=_SAME_SITE)
def owner_task_answer(request: Request, task_id: str, answer: str = Form("")):
    """The owner finishes an owner-only task from 질문함. A non-empty answer is appended to the task body.
    The task becomes done and Lucy gets an owner_answered webhook with the task id."""
    try:
        q = db.answer_owner_task(task_id, answer)
    except db.TaskError as e:
        if e.code == 404:
            raise HTTPException(status_code=404)
        return _page(request, "questions.html", status_code=e.code, error="답변이 너무 길거나 이미 끝난 작업입니다.",
                     **_questions_ctx(request, "owner"))
    events.record("owner_answered", "ok", actor="owner", task_id=task_id, repo=q["repo"], pr=q["pr"],
                  note=f"{q['title']}: {q['answer'][:150]}", notify=False)
    lucy_webhook.notify_owner_answered(q)
    return RedirectResponse("/questions?to=owner", status_code=303)


@router.post("/questions/lucy/{qid}/answer", dependencies=_SAME_SITE)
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
    return _page(request, "hermes.html", lane=None, active="hermes", h=hermes_status.fetch(), m=muse_status.view(), ops=mcp_mod.ops_rules())


@router.get("/agents", response_class=HTMLResponse)
def agents_page(request: Request):
    """Admin tab (owner only): issue an /mcp key, and connected agents (name, role, lanes, last used) with a revoke button.
    100 per page (?page=N)."""
    from . import oauth

    if (blocked := oauth.owner_gate(request)) is not None:
        return blocked
    return _agents_view(request)


def _agents_view(request: Request, **extra) -> HTMLResponse:
    from . import auth, oauth

    pg = paging.build(request, "page", request.query_params.get("page"), oauth.count_connections())
    legacy = [name for env, name in auth.AGENT_NAME.items() if auth.token_value(env)]
    return _page(request, "agents.html", lane=None, active="agents", rows=oauth.list_connections(pg["offset"], pg["limit"]),
                 pg=pg, avatar_rows=avatar_rows(), legacy=legacy, roles=agents_mod.AGENTS, key_days=oauth.KEY_DAYS, mcp_url=oauth.base_url(request) + "/mcp",
                 **extra)


@router.post("/agents/issue", response_class=HTMLResponse)
async def agents_issue(request: Request):
    """Owner issues a fixed /mcp key (for apps with a plain API key field). The key is shown once, never stored."""
    from . import oauth

    if (blocked := oauth.owner_gate(request)) is not None:
        return blocked
    if not oauth.same_origin(request):
        return HTMLResponse("잘못된 요청", status_code=403)
    form = await request.form()
    grant = oauth.parse_grant(form)
    scope, days = form.get("scope"), form.get("days", "")
    if isinstance(grant, str):
        error = grant
    elif scope not in oauth.SCOPES or not str(days).isdigit() or int(days) not in oauth.KEY_DAYS:
        error = "권한과 기간을 목록에서 고르세요."
    else:
        agent, role, lanes = grant
        key = oauth.issue_key(agent, role, lanes, scope, int(days))
        resp = _agents_view(request, issued={"agent": agent, "key": key})
        resp.headers["Cache-Control"] = "no-store"
        return resp
    resp = _agents_view(request, issue_error=error)
    resp.status_code = 400
    return resp


def avatar_rows() -> list[dict]:
    """Every agent the home flow shows (same ids as flowsvg), with its picture URL ("" = robot icon)."""
    st = flow.state()
    personal, company = flowsvg.agent_groups(st)
    rows, seen = [], set()
    for ident, label, _role in [("lucy", "루시", ""), ("tachikoma", "타치코마", ""), ("hermes", "에르메스", ""), ("muse", "미우", ""), *personal, *company]:
        if ident in seen or not avatars_mod.valid_id(ident):
            continue
        seen.add(ident)
        rows.append({"id": ident, "label": label, "url": avatar_url(ident), "custom": avatars_mod.uploaded(ident) is not None})
    return rows


@router.get("/avatars/{ident}")
def avatar_file(ident: str):
    p = avatars_mod.uploaded(ident)
    if p is None:
        raise HTTPException(status_code=404, detail="no picture")
    return FileResponse(p, media_type=avatars_mod.EXTS[p.suffix[1:]],
                        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.post("/agents/avatar/{ident}", response_class=HTMLResponse)
async def agents_avatar(request: Request, ident: str):
    """Owner uploads (field "file") or resets (field "action"=reset) the picture of one agent."""
    from . import oauth

    if (blocked := oauth.owner_gate(request)) is not None:
        return blocked
    if not oauth.same_origin(request):
        return HTMLResponse("잘못된 요청", status_code=403)
    if not avatars_mod.valid_id(ident) or ident not in {r["id"] for r in avatar_rows()}:
        return HTMLResponse("알 수 없는 에이전트입니다.", status_code=404)
    form = await request.form()
    if form.get("action") == "reset":
        avatars_mod.reset(ident)
        return RedirectResponse("/agents#avatars", status_code=303)
    f = form.get("file")
    if f is None or not hasattr(f, "read"):
        error = "파일을 고르세요."
    else:
        error = avatars_mod.save_upload(ident, await f.read(avatars_mod.MAX_BYTES + 1))
    if error is None:
        return RedirectResponse("/agents#avatars", status_code=303)
    resp = _agents_view(request, avatar_error=error, avatar_error_id=ident)
    resp.status_code = 400
    return resp


@router.post("/agents/{token_id}/revoke")
def agents_revoke(request: Request, token_id: int):
    from . import oauth

    if (blocked := oauth.owner_gate(request)) is not None:
        return blocked
    if not oauth.same_origin(request):
        return HTMLResponse("잘못된 요청", status_code=403)
    oauth.revoke_token(token_id)
    return RedirectResponse("/agents", status_code=303)


def _settings_view(request: Request, errors: dict | None = None, status_code: int = 200,
                   posted: dict | None = None) -> HTMLResponse:
    from . import settings_view

    return _page(request, "settings.html", status_code=status_code, lane=None, active="settings", groups=settings_view.groups(),
                 secrets=settings_view.secrets_view(), errors=errors or {}, posted=posted or {})


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request):
    """Owner only: non-secret settings with their source (db/env/default). Secrets are listed read-only."""
    from . import oauth

    if (blocked := oauth.owner_gate(request)) is not None:
        return blocked
    return _settings_view(request)


@router.post("/settings", dependencies=_SAME_SITE)
async def settings_save(request: Request):
    from . import oauth, settings_view

    if (blocked := oauth.owner_gate(request)) is not None:
        return blocked
    form = {k: v for k, v in (await request.form()).items() if isinstance(v, str)}
    if form.get("reset"):
        if not settings_view.reset(form["reset"]):
            raise HTTPException(status_code=400, detail="unknown setting")
        return RedirectResponse("/settings?msg=settings-reset", status_code=303)
    saved, errors = settings_view.apply(form)
    if errors:
        return _settings_view(request, errors=errors, status_code=400, posted=form)
    return RedirectResponse("/settings?msg=settings-saved" if saved else "/settings", status_code=303)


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
def repos_page(request: Request, q: str = ""):
    """Per-repo auto merge settings. Reads only the database (a background loop fills the GitHub facts).
    ?q= searches the repo name before paging. 100 per page (?page=N)."""
    t0 = time.perf_counter()
    q = q.strip()[:100]
    repos = automerge.filter_repos(automerge.known_repos(), q)  # one read for each request
    t1 = time.perf_counter()
    pg = paging.build(request, "page", request.query_params.get("page"), len(repos))
    rows = automerge.policies_from_db(repos[pg["offset"]:pg["offset"] + pg["limit"]])
    t2 = time.perf_counter()
    resp = _page(request, "repos.html", lane=None, active="repos", rows=rows, pg=pg, q=q,
                 github_on=automerge.github.enabled(), runner_on=automerge.nas_runner.enabled())
    log.debug("/repos known=%.0fms policies=%.0fms render=%.0fms rows=%d total=%d", (t1 - t0) * 1000,
              (t2 - t1) * 1000, (time.perf_counter() - t2) * 1000, len(rows), len(repos))
    return resp


@router.post("/repos", dependencies=_SAME_SITE)
def repos_save(request: Request, repo: str = Form(""), auto_merge: str = Form(""), deploy_task: str = Form(""),
               ci_mode: str = Form("auto"), page: str = Form(""), q: str = Form("")):
    try:
        automerge.set_policy(repo, auto_merge == "1", deploy_task, ci_mode)
    except db.TaskError as e:
        raise HTTPException(status_code=e.code, detail=e.message)
    args = ([("q", q.strip()[:100])] if q.strip() else []) + ([("page", str(paging.parse_page(page)))] if paging.parse_page(page) > 1 else [])
    return RedirectResponse("/repos" + ("?" + urlencode(args) if args else ""), status_code=303)


@router.get("/events", response_class=HTMLResponse)
def events_page(request: Request, task: str = "", tag: str = "", kind: str = "", result: str = "", actor: str = "",
                q: str = ""):
    """문서함: what Lucy did and every MCP state change, by day and task. Read only. 100 per page, newest first (?page=N).
    Filters (task, tag, kind, result, actor, q) all run in SQL. Repeated rows show as one row with a ×N badge."""
    t0 = time.perf_counter()
    pg = paging.build(request, "page", request.query_params.get("page"), events.count_events(task or None, tag or None, kind, result, actor, q))
    t1 = time.perf_counter()
    rows = events.list_events(task or None, pg["limit"], pg["offset"], tag or None, kind, result, actor, q)
    t2 = time.perf_counter()
    days: dict[str, list[dict]] = {}
    for grp in events.group_events(rows):
        days.setdefault(grp["day"], []).append(grp)
    tags = events.recent_tags()
    t3 = time.perf_counter()
    flt = {"task": task, "kind": kind, "result": result if result in events.RESULTS else "", "actor": actor,
           "q": events.clean_q(q)}

    def ev_qs(tag_value: str = "") -> str:
        args = [(k, v) for k, v in flt.items() if v] + ([("tag", tag_value)] if tag_value else [])
        return ("?" + urlencode(args)) if args else ""

    resp = _page(request, "events.html", lane=None, active="events", ev_qs=ev_qs, days=days, task=task, tag=tag, pg=pg, tags=tags,
                 kind=kind, result=result if result in events.RESULTS else "", actor=actor, q=events.clean_q(q),
                 kind_list=events.kind_options(), actor_list=events.actor_options(),
                 kind_label=events.kind_label, result_label=events.RESULT_LABEL, result_list=events.RESULTS)
    log.debug("/events count=%.0fms list=%.0fms group+tags=%.0fms render=%.0fms rows=%d", (t1 - t0) * 1000,
              (t2 - t1) * 1000, (t3 - t2) * 1000, (time.perf_counter() - t3) * 1000, len(rows))
    return resp


def _inbox_page(request: Request, lane: str | None, p: str, pri: str = "", sort: str = "", q: str = "", repo: str = ""):
    """Shared list page. `lane` None = personal and company merged. Each section is sliced in SQL, 100 per page."""
    # Priority tab = triage value. "" is all, "none" is tasks without triage.
    if p not in PRIORITY_TABS_KEYS:
        p = ""
    if pri not in db.PRIORITIES:
        pri = ""
    sort = sort if sort == "priority" else ""
    q = q.strip()[:100]
    repo = repo.strip() if db._REPO_RE.match(repo.strip()) else ""
    named = tuple(st for sec in SECTIONS for st in sec[3])
    specs = [(key, label, ic, sts, None, opened) for key, label, ic, sts, opened in SECTIONS]
    specs.append(("other", "기타", "ellipsis", None, named, False))
    groups = []
    totals = {}
    for key, label, ic, sts, excl, opened in specs:
        owner = "only" if key == "owner" else "exclude"
        if key == "owner":
            sts = None
        pname = f"page_{key}"
        raw = request.query_params.get(pname)
        items, info = db.page_tasks(lane, sts, excl or (), p, raw, pri, sort, owner, light=True, q=q, repo=repo)
        pg = paging.build(request, pname, raw, info["total"])
        totals[key] = info["total"]
        groups.append([key, label, ic, items, opened or raw is not None, pg])
    # Only the first non-empty working section opens. Hold and finished stay shut (unless paged).
    first = next((k for k in WORK_KEYS if totals.get(k)), "inbox")
    for g in groups:
        if g[0] in WORK_KEYS:
            g[4] = g[0] == first or request.query_params.get(f"page_{g[0]}") is not None
    summary = []
    for label, ic, keys in SUMMARY:
        n = sum(totals.get(k, 0) for k in keys)
        target = next((k for k in keys if totals.get(k)), None)
        summary.append((label, ic, n, target))
    repos = sorted(set(repo_choices("personal") + repo_choices("company")) if lane is None else set(repo_choices(lane)))
    if repo and repo not in repos:
        repos = sorted([*repos, repo])
    return _page(request, "lane.html", lane=lane, active="inbox", groups=groups, summary=summary, tab=p, pri=pri, sort=sort,
                 q=q, repo=repo, repo_list=repos, found=sum(totals.values()), next_here=_here(request),
                 usage=_usage_view() if lane in (None, "personal") else None,
                 company_usage=_company_usage_view() if lane == "company" else None)


# --- 대화방 (chatroom). Defined before the /{lane} catch-alls. The sender of every post here is "owner".
CHAT_STATUS = ("open", "paused", "archived")


def _chat_call(request: Request, fn, *a):
    """Run a chat call; a rule violation becomes the fixed error page with the same status."""
    try:
        return fn(*a), None
    except db.TaskError as e:
        return None, error_page(request, e.code, e.message if e.code < 500 else None)


@router.get("/chat", response_class=HTMLResponse)
def chat_list(request: Request, status: str = "open"):
    status = status if status in CHAT_STATUS else "open"
    total = chat_mod.ui_threads(status, 0, 0)[1]
    pg = paging.build(request, "page", request.query_params.get("page"), total)
    rows, _ = chat_mod.ui_threads(status, pg["limit"], pg["offset"])
    return _page(request, "chat.html", lane=None, active="chat", rows=rows, pg=pg, status=status, room_paused=chat_mod.room_paused())


@router.post("/chat/room", dependencies=_SAME_SITE)
def chat_room(request: Request, paused: str = Form("")):
    chat_mod.set_room_paused(paused == "1")
    return RedirectResponse("/chat", status_code=303)


@router.post("/chat", dependencies=_SAME_SITE)
def chat_create(request: Request, title: str = Form(""), task_id: str = Form(""), repo: str = Form(""), pr: str = Form(""),
                gbrain_note_id: str = Form(""), wiki_slug: str = Form(""), body: str = Form("")):
    out, err = _chat_call(request, chat_mod.ui_create, {"title": title, "task_id": task_id, "repo": repo, "pr": pr,
                                                        "gbrain_note_id": gbrain_note_id, "wiki_slug": wiki_slug, "body": body})
    return err or RedirectResponse(f"/chat/{out['id']}", status_code=303)


@router.get("/chat/{thread_id}", response_class=HTMLResponse)
def chat_thread(request: Request, thread_id: str):
    t, err = _chat_call(request, chat_mod.ui_thread, thread_id)
    if err:
        return err
    # Oldest to newest. Without ?page the newest page is shown (last page).
    raw = request.query_params.get("page") or 10 ** 9
    pg = paging.build(request, "page", raw, t["message_count"])
    path = request.url.path
    pg["prev"] = f"{path}?page={pg['page'] - 1}" if pg["page"] > 1 else None
    pg["next"] = f"{path}?page={pg['page'] + 1}" if pg["page"] < pg["pages"] else None
    msgs = chat_mod.ui_messages(t["id"], pg["limit"], pg["offset"])
    return _page(request, "chat_thread.html", lane=None, active="chat", t=t, messages=msgs, pg=pg)


@router.post("/chat/{thread_id}/reply", dependencies=_SAME_SITE)
def chat_reply(request: Request, thread_id: str, body: str = Form(""), mentions: list[str] = Form(default_factory=list),
               mention_reason: str = Form("")):
    out, err = _chat_call(request, chat_mod.ui_post, thread_id, {"body": body, "mentions": mentions, "mention_reason": mention_reason})
    return err or RedirectResponse(f"/chat/{thread_id}", status_code=303)


@router.post("/chat/{thread_id}/status", dependencies=_SAME_SITE)
def chat_status(request: Request, thread_id: str, status: str = Form("")):
    _, err = _chat_call(request, chat_mod.set_status, thread_id, status)
    return err or RedirectResponse(f"/chat/{thread_id}", status_code=303)


@router.post("/chat/{thread_id}/decisions", dependencies=_SAME_SITE)
def chat_pin(request: Request, thread_id: str, body: str = Form("")):
    _, err = _chat_call(request, chat_mod.pin_decision, chat_mod.OWNER, {"thread_id": thread_id, "body": body})
    return err or RedirectResponse(f"/chat/{thread_id}", status_code=303)


@router.post("/chat/{thread_id}/decisions/{decision_id}/delete", dependencies=_SAME_SITE)
def chat_unpin(request: Request, thread_id: str, decision_id: str):
    _, err = _chat_call(request, chat_mod.unpin_decision, thread_id, decision_id)
    return err or RedirectResponse(f"/chat/{thread_id}", status_code=303)


@router.post("/chat/{thread_id}/messages/{message_id}/task", dependencies=_SAME_SITE)
def chat_make_task(request: Request, thread_id: str, message_id: str, title: str = Form(""), repo: str = Form(""),
                   prompt: str = Form("")):
    def run():
        ta = chat_mod.task_args({"thread_id": thread_id, "message_id": message_id, "title": title, "prompt": prompt, "repo": repo})
        tid = ta.pop("_thread")
        task = db.create_task(ta["lane"], ta["title"], None, ta["triage"], ta["repo"], ta["prompt"])
        tachikoma.kick()
        return chat_mod.link_task(chat_mod.OWNER, tid, task)
    _, err = _chat_call(request, run)
    return err or RedirectResponse(f"/chat/{thread_id}", status_code=303)


@router.get("/inbox", response_class=HTMLResponse)
def inbox_page(request: Request, l: str = "", p: str = "", pri: str = "", sort: str = "", q: str = "", repo: str = ""):
    """The one inbox. `l` picks personal or company. Empty = both lanes merged."""
    return _inbox_page(request, l if l in db.LANES else None, p, pri, sort, q, repo)


@router.get("/{lane}", response_class=HTMLResponse)
def lane_page(request: Request, lane: str, p: str = "", pri: str = "", sort: str = "", q: str = "", repo: str = ""):
    """Lane list (kept for old links). Same page as /inbox?l=<lane>."""
    _lane(lane)
    return _inbox_page(request, lane, p, pri, sort, q, repo)


@router.get("/{lane}/new", response_class=HTMLResponse)
def new_form(request: Request, lane: str):
    _lane(lane)
    return _page(request, "new.html", lane=lane, error=None, form={}, repos=repo_choices(lane),
                 max_count=attachments.max_count())


@router.post("/{lane}/tasks", dependencies=_SAME_SITE)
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


@router.post("/{lane}/tasks/{task_id}", dependencies=_SAME_SITE)
def edit(request: Request, lane: str, task_id: str,
         title: str = Form(""), body: str = Form(""), triage: str = Form(""), repo: str = Form(""),
         prompt: str = Form(""), timeout_min: str = Form(""), base: str = Form(""),
         extra_repos: str | None = Form(None), priority: str | None = Form(None), next: str = Form(""),
         rev: str | None = Form(None), force: str = Form("")):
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
        # rev is the updated_at the form was rendered with. force=1 or no rev: no check.
        db.update_task(task_id, fields, expected_updated_at=None if force == "1" else rev)
    except db.TaskError as e:
        stored = _task(lane, task_id)
        task = {**stored, **fields}
        if e.code == 409:
            differs = {k: stored[k] for k in ("title", "body", "prompt") if (stored[k] or "") != (fields[k] or "")}
            return _task_page(request, lane, task, None, 409, conflict=differs, form_rev=rev)
        return _task_page(request, lane, task, e.message, e.code, form_rev=rev)
    tachikoma.kick()
    return RedirectResponse(_back(next, f"/{lane}", "saved"), status_code=303)


@router.post("/{lane}/tasks/{task_id}/priority", dependencies=_SAME_SITE)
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
    return RedirectResponse(_safe_next(next, f"/{lane}/tasks/{task_id}"), status_code=303)


@router.post("/{lane}/tasks/{task_id}/triage-toggle", dependencies=_SAME_SITE)
def toggle_triage(request: Request, lane: str, task_id: str, to: str = Form(""), next: str = Form("")):
    """Start or stop from the list: switch the triage between now (start) and prep (stop). Nothing else changes."""
    _lane(lane)
    task = _task(lane, task_id)
    if to not in ("now", "prep"):
        return _task_page(request, lane, task, "분류는 바로 또는 준비 필요만 고를 수 있습니다.", 400)
    if task["status"] not in db.TRIAGE_OPEN:
        return _task_page(request, lane, task, "이미 진행 중이거나 끝난 작업은 시작·멈춤을 바꿀 수 없습니다.", 409)
    try:
        db.update_task(task_id, {"triage": to})
    except db.TaskError as e:
        return _task_page(request, lane, task, e.message, e.code)
    tachikoma.kick()
    return RedirectResponse(_safe_next(next, f"/{lane}/tasks/{task_id}"), status_code=303)


@router.post("/{lane}/tasks/{task_id}/attachments", dependencies=_SAME_SITE)
async def add_attachments(request: Request, lane: str, task_id: str, images: list[UploadFile] = File(default_factory=list),
                          next: str = Form("")):
    _lane(lane)
    task = _task(lane, task_id)
    try:
        items = await _read_uploads(images)
        if not items:
            raise attachments.AttachmentError("선택한 이미지가 없습니다.", 400)
        attachments.add_many(task_id, items)
    except db.TaskError as e:
        return _task_page(request, lane, task, e.message, e.code)
    return RedirectResponse(_back(next, f"/{lane}/tasks/{task_id}"), status_code=303)


@router.post("/{lane}/tasks/{task_id}/attachments/{att_id}/delete", dependencies=_SAME_SITE)
def delete_attachment(lane: str, task_id: str, att_id: str, next: str = Form("")):
    _lane(lane)
    _task(lane, task_id)
    try:
        attachments.delete(task_id, att_id)
    except db.TaskError:
        raise HTTPException(status_code=404)
    return RedirectResponse(_back(next, f"/{lane}/tasks/{task_id}"), status_code=303)


@router.get("/{lane}/tasks/{task_id}/attachments/{att_id}")
def show_attachment(lane: str, task_id: str, att_id: str):
    _lane(lane)
    _task(lane, task_id)
    att = attachments.get(att_id)
    data = attachments.read_bytes(att) if att and att["task_id"] == task_id else None
    if att is None or data is None:
        raise HTTPException(status_code=404)
    return Response(content=data, media_type=att["mime"], headers={"X-Content-Type-Options": "nosniff"})


@router.post("/{lane}/tasks/{task_id}/approve", dependencies=_SAME_SITE)
def approve(request: Request, lane: str, task_id: str, next: str = Form("")):
    _lane(lane)
    task = _task(lane, task_id)
    try:
        db.approve_task(task_id)
    except db.TaskError as e:
        return _task_page(request, lane, task, "기획서 승인은 준비 상태에서만 할 수 있습니다.", e.code)
    tachikoma.kick()
    return RedirectResponse(_back(next, f"/{lane}/tasks/{task_id}", "approved"), status_code=303)


_CLOSE_NOTE = {"done": "완료", "closed": "종료", "new": "다시 열기"}


@router.post("/{lane}/tasks/{task_id}/approve-merge", dependencies=_SAME_SITE)
def approve_merge(request: Request, lane: str, task_id: str, next: str = Form("")):
    """Owner merges a PR the auto merge rules held back. Deploy and main CI follow as usual."""
    _lane(lane)
    task = _task(lane, task_id)
    ok, msg = automerge.approve_merge(task_id)
    if not ok:
        return _task_page(request, lane, task, msg, 409)
    return RedirectResponse(_back(next, f"/{lane}/tasks/{task_id}", "approved"), status_code=303)


@router.post("/{lane}/tasks/{task_id}/status", dependencies=_SAME_SITE)
def change_status(request: Request, lane: str, task_id: str, status: str = Form(""), next: str = Form("")):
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
    return RedirectResponse(_back(next, f"/{lane}", {"done": "done", "closed": "closed", "new": "reopened"}[status]), status_code=303)


@router.post("/{lane}/tasks/{task_id}/recheck", dependencies=_SAME_SITE)
def recheck(request: Request, lane: str, task_id: str, next: str = Form("")):
    """Owner asks to check the repo lock now instead of waiting for the next tick. It never skips the lock."""
    _lane(lane)
    task = _task(lane, task_id)
    try:
        state = automerge.recheck(task)
    except Exception as e:  # noqa: BLE001 - show the page again; the tick loop keeps trying
        log.warning("recheck failed: %s", type(e).__name__)
        state = "failed"
    msg = {"sent": "recheck_sent", "released": "recheck_held", "waiting": "recheck_wait"}.get(state, "recheck_failed")
    return RedirectResponse(_back(next, f"/{lane}/tasks/{task_id}", msg) if _safe_next(next, "") else
                            f"/{lane}/tasks/{task_id}?msg={msg}", status_code=303)


@router.post("/{lane}/tasks/{task_id}/resend", dependencies=_SAME_SITE)
def resend(request: Request, lane: str, task_id: str, next: str = Form("")):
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
    return RedirectResponse(_back(next, f"/{lane}/tasks/{task_id}", "resent"), status_code=303)
