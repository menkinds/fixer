"""Live state for the home page: agent cards and flow glows. No secret, no prompt, no answer text.

Agent list: a background refresh calls GBrain `GET {FIXER_GBRAIN_URL}/api/agents` (Bearer FIXER_GBRAIN_AGENTS_TOKEN) when both are set.
The page reads only the last good list (memory, then database). Else the built-in list. Active state comes from FIXER (running task, last_seen), not GBrain.
"""

import json
import math
import os
import re
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from . import db, settings_store, usage
from .logging_setup import get_logger

log = get_logger("fixer.flow")

ACTIVE_SECONDS = 600  # a last_seen newer than this counts as active
GBRAIN_TIMEOUT = 15.0  # auth, then about 10 profile-summary reads
MAX_AGENTS = 24

FALLBACK = (  # (key, name, summary, group): only while GBrain cannot be read
    ("lucy", "루시", "검토, 머지, 질문 답변", ""),
    ("lara", "라라", "개인 작업 실행 (claude-hook)", ""),
    ("motoko", "모토코", "회사 작업 러너", "company"),
    ("tachikoma", "타치코마", "작업 분배 (디스패처)", ""),
)
GROUPS = ("", "company", "sub")  # GBrain token group: "" 일반(개인), company 회사, sub 서브 에이전트
ALIASES = {"루시": "lucy", "lucy": "lucy", "라라": "lara", "lara": "lara", "모토코": "motoko", "motoko": "motoko",
           "타치코마": "tachikoma", "tachikoma": "tachikoma"}
# Old names that GBrain tokens (or old callers) may still send. Accepted only at this boundary, mapped to the current
# id, with a deprecation warning. No other code keeps an alias. Remove an entry when its token is gone from GBrain.
LEGACY = {"claudia": "lara", "클라우디아": "lara", "kusanagi": "motoko", "쿠사나기": "motoko",
          "codex": "v", "코덱스": "v", "valerie": "v"}
# Names of the agents that FIXER knows by id (fixed nodes). Matched case-insensitively.
KNOWN = {"탈리아": "talia", "talia": "talia", "키위": "kiwi", "kiwi": "kiwi", "레베카": "rebecca", "rebecca": "rebecca",
         "바토": "bato", "bato": "bato", "v": "v",
         # fixed leadership nodes: the GBrain token "miu" is the 미우 (muse) agent, not a separate worker
         "miu": "muse", "미우": "muse", "muse": "muse", "뮤즈": "muse",
         "hermes": "hermes", "에르메스": "hermes", "헤르메스": "hermes"}
DISPLAY = {"lara": "라라", "motoko": "모토코", "v": "V"}
_warned: set[str] = set()


def canon(name: str) -> str | None:
    """Current agent id for a token or display name (case-insensitive), or None if FIXER has no fixed id for it."""
    n = " ".join((name or "").split())
    c = n.casefold()
    if c in LEGACY:
        if c not in _warned:
            _warned.add(c)
            log.warning("deprecated agent name %r is mapped to %r; rename it in GBrain", n, LEGACY[c])
        return LEGACY[c]
    return ALIASES.get(n) or ALIASES.get(c) or KNOWN.get(n) or KNOWN.get(c)


def group_of(raw) -> str:
    """'company' or 'personal' from a GBrain group value. Unknown or empty = personal (the safe side)."""
    return "company" if isinstance(raw, str) and raw.strip().casefold() in ("company", "회사") else "personal"


NO_SAMPLE = {"motoko": "러너 연결 전", "tachikoma": "해당 없음"}
_cache: dict = {"key": None, "agents": None, "failed": False, "attempt": None}  # last good list + last refresh result
AGENTS_ERROR = "GBrain 에이전트 목록을 불러오지 못해 기본 카드를 보여요."
REFRESH_SECONDS = 300  # the background refresh runs every 5 minutes
KV_KEY = "gbrain_agents"
_refresh_lock = threading.Lock()


def _clip(v, n: int) -> str:
    return " ".join(v.split())[:n] if isinstance(v, str) else ""


_BLOCK_ID = re.compile(r"(?<!\S)\^[a-z0-9-]+(?=\s|$)")
_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_WIKI = re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]")
_TAG = re.compile(r"<[^>]*>")
_HEAD = re.compile(r"^\s{0,3}#{1,6}(?:\s+|$)")
_LIST = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?")
_QUOTE = re.compile(r"^\s*>+\s?")
_EMPH = re.compile(r"\*\*|__|~~|`|\*")


def clean_profile(text) -> str:
    """Pure. Turn a markdown profile into one plain line: no block ids, heading marks, emphasis, link syntax,
    list marks or HTML tags. Link text stays. Spaces collapse."""
    if not isinstance(text, str):
        return ""
    lines = []
    for ln in _TAG.sub(" ", text).splitlines():
        ln = _QUOTE.sub("", _LIST.sub("", _HEAD.sub("", ln)))
        ln = _BLOCK_ID.sub(" ", _WIKI.sub(r"\1", _LINK.sub(r"\1", ln)))
        lines.append(_EMPH.sub("", ln))
    return " ".join(" ".join(lines).split())


def clip_profile(text: str, n: int = 200) -> str:
    """Pure. Cut at the last sentence end (. ! ? so 다. 요. too) within n characters.
    With no sentence end, cut at the last space and add an ellipsis."""
    t = " ".join(text.split()) if isinstance(text, str) else ""
    if len(t) <= n:
        return t
    best = -1
    for i, ch in enumerate(t[:n]):
        if ch in ".!?" and (i + 1 >= len(t) or t[i + 1].isspace()):
            best = i
    if best > 0:
        return t[:best + 1]
    sp = t.rfind(" ", 0, n)
    return (t[:sp] if sp > 0 else t[:n - 1]).rstrip() + "…"


def _config() -> tuple[str, str] | None:
    url = settings_store.get("FIXER_GBRAIN_URL").strip().rstrip("/")
    token = os.environ.get("FIXER_GBRAIN_AGENTS_TOKEN", "").strip()
    return (url, token) if url and token else None


def fetch_gbrain() -> list[dict]:
    """The one network call. Only the refresh uses it, never a page request. Raise on any problem."""
    cfg = _config()
    if not cfg:
        raise ValueError("not configured")
    url, token = cfg
    req = urllib.request.Request(url + "/api/agents", headers={
        "Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": "fixer-home/0.1"})
    with urllib.request.urlopen(req, timeout=GBRAIN_TIMEOUT) as resp:  # noqa: S310 - URL from .env
        data = json.loads(resp.read(1 << 20))
    items = data.get("agents") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ValueError("agents is not a list")
    out = []
    for it in items[:MAX_AGENTS]:
        name = _clip(it.get("name"), 40) if isinstance(it, dict) else ""
        if not name:
            raise ValueError("agent without name")
        group = it.get("group") if it.get("group") in GROUPS else ""  # unknown or missing: personal
        out.append({"name": name, "profile_summary": clip_profile(clean_profile(it.get("profile_summary"))),
                    "last_used": _clip(it.get("last_used"), 40), "group": group})
    if not out:
        raise ValueError("empty agent list")
    return out


def refresh_gbrain() -> bool:
    """Call GBrain. On success keep the list in memory and in the database. A failure keeps the last good list."""
    cfg = _config()
    if not cfg:
        return False
    with _refresh_lock:
        _cache["attempt"] = time.monotonic()
        try:
            out = fetch_gbrain()
        except Exception as e:  # noqa: BLE001 - keep the last good list
            log.warning("gbrain agents call failed: %s", type(e).__name__)
            _cache["failed"] = True
            return False
        _cache.update(key=cfg, agents=out, failed=False)
        try:
            db.kv_set(KV_KEY, json.dumps(out, ensure_ascii=False))
        except Exception as e:  # noqa: BLE001 - the memory copy still works
            log.warning("gbrain agents save failed: %s", type(e).__name__)
        return True


def _kick_refresh() -> None:
    """Start one background refresh when the last try is older than 5 minutes. Never wait for it."""
    at = _cache["attempt"]
    if (at is not None and time.monotonic() - at < REFRESH_SECONDS) or _refresh_lock.locked():
        return
    _cache["attempt"] = time.monotonic()
    threading.Thread(target=refresh_gbrain, name="gbrain-refresh", daemon=True).start()


def reset_cache() -> None:
    _cache.update(key=None, agents=None, failed=False, attempt=None)


def _gbrain_list() -> tuple[list[dict] | None, bool]:
    """Return (agents, failed) from memory or the database. No network call here, so a page never waits."""
    cfg = _config()
    if not cfg:
        return None, False
    if _cache["agents"] is None or _cache["key"] != cfg:
        try:
            saved = json.loads(db.kv_get(KV_KEY) or "null")
        except Exception:  # noqa: BLE001
            saved = None
        if isinstance(saved, list) and saved:
            _cache.update(key=cfg, agents=saved)
    _kick_refresh()
    if _cache["agents"]:
        return _cache["agents"], False
    return None, bool(_cache["failed"])


def start_refresher(stop: threading.Event) -> threading.Thread | None:
    """Scheduler hook: refresh every 5 minutes until stop is set."""
    if not _config():
        return None

    def loop():
        while not stop.is_set():
            refresh_gbrain()
            stop.wait(REFRESH_SECONDS)

    t = threading.Thread(target=loop, name="gbrain-refresh-loop", daemon=True)
    t.start()
    return t


def _kst(ts: str | None) -> str:
    from .ui import kst

    return kst(ts) if ts else ""


def _fresh(ts: str | None) -> bool:
    dt, now = db.parse_ts(ts), datetime.now(timezone.utc)
    return dt is not None and 0 <= (now - dt).total_seconds() < ACTIVE_SECONDS


FRESH_FULL_HOURS = 1       # up to 1 hour: full brightness
FRESH_FLOOR_HOURS = 336    # 14 days: the floor
FRESH_FLOOR = 0.2
FRESH_NONE = 0.12          # no record at all
_KST = timezone(timedelta(hours=9))


def freshness(seconds: float | None) -> float:
    """Brightness 0.0-1.0 from seconds since the last contact. None = no record."""
    if seconds is None:
        return FRESH_NONE
    h = max(0.0, seconds) / 3600
    if h <= FRESH_FULL_HOURS:
        return 1.0
    if h >= FRESH_FLOOR_HOURS:
        return FRESH_FLOOR
    return 1 - 0.8 * math.log(h) / math.log(FRESH_FLOOR_HOURS)


def relative_ko(seconds: float) -> str:
    s = max(0, int(seconds))
    if s < 60:
        return "방금"
    if s < 3600:
        return f"{s // 60}분 전"
    if s < 86400:
        return f"{s // 3600}시간 전"
    return f"{s // 86400}일 전"


def badge_text(seconds: float | None) -> str:
    """Short pill text for the agent card."""
    if seconds is None:
        return "기록 없음"
    if seconds >= FRESH_FLOOR_HOURS * 3600:
        return "14일+"
    return relative_ko(seconds)


def contact_info(last_seen: str | None, last_used: str | None, running: bool, now: datetime) -> dict:
    """last_contact = the newest of last_seen and last_used. A running task forces freshness 1.0.

    Only the agent's own two times are read, so a company agent never reads personal data."""
    best = None
    for ts in (last_seen, last_used):
        dt = db.parse_ts(ts)
        if dt is not None and (best is None or dt > best):
            best = dt
    age = None if best is None else max(0.0, (now - best).total_seconds())
    if best is None:
        text = "마지막 접속 기록 없음"
    else:
        text = f"마지막 접속 {relative_ko(age)} ({best.astimezone(_KST).strftime('%m/%d %H:%M')} KST)"
    return {"last_contact": best.isoformat() if best else None, "last_contact_text": text,
            "freshness": 1.0 if running else round(freshness(age), 3), "contact_none": best is None and not running,
            "contact_badge": "방금" if running else badge_text(age)}


def _usage(key: str) -> dict:
    u = {"percent": None, "reset": "", "note": "", "recorded_at": "", "text": NO_SAMPLE.get(key, "기록 없음")}
    pct = reset = note = rec = None
    if key == "lara":
        s = usage.latest()
        if s and s["five_util"] is not None:
            pct, rec, note = usage._pct(s["five_util"]), s["observed_at"], "5시간 창"
            reset = usage._reset_text(s["five_reset"])
    elif key in db.REPORT_AGENTS:
        s = db.latest_agent_usage(key)
        if s:
            pct, rec, note = s["percent_used"], s["recorded_at"], s["plan_note"] or ""
    if pct is None:
        return u
    left = max(0.0, 100 - pct)
    text = f"사용 {pct:g}% · 남음 {left:g}%" + (f" · 리셋 {reset}" if reset else "")
    u.update(percent=pct, reset=reset or "", note=note or "", recorded_at=rec or "", text=text)
    return u


DISPATCH_SECONDS = 300   # a dispatch this recent keeps the tachikoma edge active
ERROR_SECONDS = 3600     # a failed task this recent paints its agent node red (also a red CI/merge/deploy/main CI row)
MERGE_SECONDS = 120      # a merge this recent keeps the ci -> merge edge active (the green-CI state alone is too short to see)
CLOSED = ("done", "closed", "archived")
EDGE_TO = {  # edge id -> node at its end (breathes while the edge is active)
    "edge-you-lucy": "lucy", "edge-lucy-fixer": "tachi", "edge-tachi-personal": "lara", "edge-tachi-company": "motoko",
    "edge-agents-repo": "repo", "edge-agents-repo-company": "repo", "edge-repo-app": "apps", "edge-app-pr": "pr",
    "edge-pr-ci": "ci", "edge-ci-merge": "merge", "edge-merge-deploy": "deploy", "edge-deploy-mainci": "mainci",
    "edge-review": "miu",
}


def _age(ts: str | None, now: datetime) -> float | None:
    dt = db.parse_ts(ts)
    return None if dt is None else (now - dt).total_seconds()


def tachi_active(tasks: list[dict], now: datetime) -> bool:
    """tasks of ONE lane. A task runs, or was dispatched in the last 5 minutes."""
    for t in tasks:
        a = _age(t.get("dispatched_at"), now)
        if t.get("status") == "running" or (a is not None and 0 <= a < DISPATCH_SECONDS):
            return True
    return False


def repo_active(tasks: list[dict]) -> bool:
    """tasks of ONE lane. A running task has a repo, or a task has an open PR."""
    return any((t.get("status") == "running" and t.get("repo")) or (t.get("pr_url") and t.get("status") not in CLOSED)
               for t in tasks)


def deploy_active(stages: list[str]) -> bool:
    """FIXER keeps the live deploy state in task_pipeline.stage (automerge): deploy_wait = a deploy runs now."""
    return "deploy_wait" in stages


def pipe_edges(rows: list[dict], now: datetime) -> set[str]:
    """Bottom pipeline edges from task_pipeline rows (stage, ci_result, merge_result, updated_at). No GitHub call.

    ci_wait = PR CI runs; ci_wait + green = CI passed, merge is next (or the row merged in the last MERGE_SECONDS);
    deploy_wait = deploy runs; mainci_wait = CI of main runs."""
    out = set()
    for r in rows:
        st = r.get("stage")
        if st == "ci_wait":
            out.add("edge-pr-ci")
            if r.get("ci_result") == "green":
                out.add("edge-ci-merge")
        elif st == "deploy_wait":
            out.add("edge-merge-deploy")
        elif st == "mainci_wait":
            out.add("edge-deploy-mainci")
        a = _age(r.get("updated_at"), now)
        if r.get("merge_result") == "merged" and a is not None and 0 <= a < MERGE_SECONDS:
            out.add("edge-ci-merge")
    return out


def pipe_errors(rows: list[dict], now: datetime) -> set[str]:
    """Pipeline nodes painted red. Only rows changed in the last ERROR_SECONDS, so a row that never leaves a red
    state does not stay red forever. A done/closed/handed-off row no longer blocks on its PR CI."""
    out = set()
    for r in rows:
        a = _age(r.get("updated_at"), now)
        if a is None or not 0 <= a < ERROR_SECONDS:
            continue
        if r.get("ci_result") in ("red", "timeout") and r.get("stage") not in ("done", "closed", "handed_off"):
            out.add("ci")
        if r.get("merge_result") == "failed":
            out.add("merge")
        if r.get("deploy_result") in ("failed", "timeout"):
            out.add("deploy")
        if r.get("main_ci_result") in ("red", "timeout"):
            out.add("mainci")
    return out


def review_active(questions: list[dict]) -> bool:
    """An open question that went to Hermes and comes from a held PR."""
    return any(q.get("route_to") == "hermes" and q.get("pr_url") for q in questions)


def you_lucy_active(escalated: int) -> bool:
    return escalated > 0


def lucy_fixer_active(last_seen: str | None, now: datetime) -> bool:
    a = _age(last_seen, now)
    return a is not None and 0 <= a < ACTIVE_SECONDS


def failed_recent(tasks: list[dict], now: datetime) -> bool:
    """tasks of ONE lane. A task failed in the last hour."""
    return any(t.get("status") == "failed" and (a := _age(t.get("updated_at"), now)) is not None and 0 <= a < ERROR_SECONDS
               for t in tasks)


def active_edges(lanes: dict[str, list[dict]], stages: list[str], hermes_qs: list[dict], escalated: int,
                 lucy_seen: str | None, now: datetime, pipe: list[dict] = ()) -> list[str]:
    """lanes: lane -> its own tasks only. Each lane is read by its own call, so no lane reads the other."""
    out = set()
    for lane, tid in (("personal", "edge-tachi-personal"), ("company", "edge-tachi-company")):
        if tachi_active(lanes.get(lane, []), now):
            out.add(tid)
    if repo_active(lanes.get("personal", [])):
        out.add("edge-agents-repo")
    if repo_active(lanes.get("company", [])):
        out.add("edge-agents-repo-company")
    if out & {"edge-agents-repo", "edge-agents-repo-company"}:
        out.update(("edge-repo-app", "edge-app-pr"))
    out |= pipe_edges(list(pipe), now)
    if deploy_active(stages):
        out.add("edge-merge-deploy")
    if review_active(hermes_qs):
        out.add("edge-review")
    if you_lucy_active(escalated):
        out.add("edge-you-lucy")
    if lucy_fixer_active(lucy_seen, now):
        out.add("edge-lucy-fixer")
    return sorted(out)


APPS_MAX = 24  # /flow.json carries at most this many apps. The page shows fewer (see flowsvg) and a +N chip.


def parse_app_links(text: str) -> dict[str, str]:
    """FIXER_APP_LINKS = "repo=url,repo2=url2". The repo is `owner/name` or only `name`. A bad pair is skipped."""
    out: dict[str, str] = {}
    for pair in (text or "").split(","):
        key, sep, url = (x.strip() for x in pair.partition("="))
        if sep and key and re.fullmatch(r"https?://[^\s<>\"']+", url):
            out[key] = url
    return out


def _active_repos(lanes: dict[str, list[dict]]) -> set[str]:
    """Repos with a running task, or a task with an open PR. `lanes` holds only tasks that are not closed."""
    return {t["repo"] for ts in lanes.values() for t in ts
            if t.get("repo") and (t.get("status") == "running" or (t.get("pr_url") and t.get("status") not in CLOSED))}


def apps(lanes: dict[str, list[dict]]) -> list[dict]:
    """The apps stage: one chip for each repo. GitHub is read ONE time (cached 10 minutes), never once for each app.

    Repos = the GitHub list (not archived) + FIXER_REPOS + the default repos + repos with active work.
    Without a GitHub list (no token or an error), every known repo. No lane is guessed: the list is not split.
    Order: active first, then by name (all of them: the caller cuts the list). No secret and no task text is in the result."""
    from . import automerge, github
    from .config import load_settings

    values = load_settings().values
    listed = github.list_repos()
    active = _active_repos(lanes)
    if listed:
        env = {x.strip() for x in values["FIXER_REPOS"].split(",") if x.strip()}
        repos = set(listed) | env | set(automerge.DEFAULT_ON) | active
    else:
        repos = set(automerge.known_repos([])) | active
    links = parse_app_links(values.get("FIXER_APP_LINKS", ""))
    owners = {r.split("/")[0] for r in repos if "/" in r}
    short = len(owners) <= 1
    out = []
    for r in sorted(repos, key=lambda r: (r not in active, r.lower())):
        name = r.split("/", 1)[1] if short and "/" in r else r
        url = links.get(r) or links.get(r.split("/")[-1]) or (f"https://github.com/{r}" if "/" in r else "")
        out.append({"repo": r, "name": name, "url": url, "active": r in active})
    return out


def _counts() -> dict:
    conn = db.connect()
    try:
        cols = "id, status, repo, pr_url, dispatched_at, updated_at"
        lanes = {ln: [dict(r) for r in conn.execute(  # one query for each lane: a lane never reads the other
            f"SELECT {cols} FROM tasks WHERE lane = ? AND status NOT IN ('archived', 'closed', 'done')", (ln,))]
                 for ln in db.LANE_BOT}
        pipe = [dict(r) for r in conn.execute(
            "SELECT stage, ci_result, merge_result, deploy_result, main_ci_result, updated_at FROM task_pipeline")]
        stages = [r["stage"] for r in pipe]
        hermes_qs = [dict(r) for r in conn.execute(
            "SELECT route_to, pr_url FROM questions WHERE status = 'open' AND route_to = 'hermes'")]
        running = [dict(r) for r in conn.execute(
            "SELECT id, title, lane FROM tasks WHERE status = 'running' ORDER BY updated_at")]
        open_q = conn.execute("SELECT COUNT(*) FROM questions WHERE status = 'open'").fetchone()[0]
        hermes_q = conn.execute("SELECT COUNT(*) FROM questions WHERE status = 'open' AND route_to = 'hermes'").fetchone()[0]
        # Same number as the 질문함 tab 용용이 답할 질문: open owner questions only. Tasks never count here.
        esc = conn.execute("SELECT COUNT(*) FROM owner_questions WHERE status = 'open'").fetchone()[0]
    finally:
        conn.close()
    return {"running": running, "open_q": open_q, "esc": esc, "hermes_q": hermes_q, "lanes": lanes,
            "stages": stages, "pipe": pipe, "hermes_qs": hermes_qs}


def state() -> dict:
    seen, c = db.agents_seen(), _counts()
    for t in c["running"]:
        t["agent"] = db.LANE_BOT[t["lane"]]
    running_by = {t["agent"] for t in c["running"]}
    listed, agents_failed = _gbrain_list()
    base = [{"key": canon(a["name"]) or "", **a} for a in listed] if listed else [
        {"key": k, "name": n, "profile_summary": p, "last_used": "", "group": g} for k, n, p, g in FALLBACK]
    agents, by_key = [], {}
    now0 = datetime.now(timezone.utc)
    for i, a in enumerate(base):
        key = a["key"] or f"x{i}"
        if key in by_key:  # one agent, several tokens (old and new name): one card, newest contact wins
            m = by_key[key]
            if (a["last_used"] or "") > (m["last_used"] or ""):
                m["last_used"], m["last_used_text"] = a["last_used"] or None, _kst(a["last_used"])
                m.update(contact_info(m["last_seen"], m["last_used"], key in running_by, now0))
            continue
        last_seen = seen.get(key) if key in db.AGENTS else None
        name = DISPLAY.get(key, a["name"]) if a["key"] and a["name"].casefold() in LEGACY else a["name"]
        by_key[key] = card = {
            "key": key, "name": name, "profile_summary": a["profile_summary"], "group": a.get("group", ""),
            "active": key in running_by or _fresh(last_seen),
            "last_seen": last_seen, "last_seen_text": _kst(last_seen),
            "last_used": a["last_used"] or None, "last_used_text": _kst(a["last_used"]),
            "usage": _usage(key),
            **contact_info(last_seen, a["last_used"] or None, key in running_by, now0),
        }
        card["last_contact_short"] = _kst(card["last_contact"]) if card["last_contact"] else ""
        agents.append(card)
    on = {a["key"] for a in agents if a["active"]}
    glow = set()
    if "lara" in running_by:
        glow.add("lara")
    if c["open_q"]:
        glow.add("inbox")
    if c["esc"]:
        glow.add("you")
    if c["hermes_q"]:
        glow.add("hermes")
    glow |= on & {"tachikoma", "lucy", "motoko", "lara"}
    glow = {"tachi" if g == "tachikoma" else g for g in glow}
    now = datetime.now(timezone.utc)
    edges = active_edges(c["lanes"], c["stages"], c["hermes_qs"], c["esc"], seen.get("lucy"), now, c["pipe"])
    wait = sorted(({"inbox"} if c["open_q"] else set()) | ({"you"} if c["esc"] else set())
                  | ({"hermes"} if c["hermes_q"] else set()))
    err = sorted({db.LANE_BOT[ln] for ln, ts in c["lanes"].items() if failed_recent(ts, now)} | pipe_errors(c["pipe"], now))
    app_list = apps(c["lanes"])
    return {
        "active_edges": edges, "edge_to": EDGE_TO, "wait_nodes": wait, "error_nodes": err,
        "apps": app_list[:APPS_MAX], "apps_more": max(0, len(app_list) - APPS_MAX), "agents": agents, "agents_error": AGENTS_ERROR if agents_failed else "",
        "running": [{k: t[k] for k in ("id", "title", "lane", "agent")} for t in c["running"]],
        "muse_usage_percent": _usage("muse")["percent"],
        "open_questions": c["open_q"], "escalated": c["esc"], "hermes_questions": c["hermes_q"],
        "scheduler_tick": seen.get("tachikoma"), "scheduler_tick_text": _kst(seen.get("tachikoma")),
        "glow": sorted(glow),
    }
