"""SVG of the FIXER chain of command. Two layouts from ONE state: desktop (960 wide) and phone (400 wide).
CSS shows one of them (max-width 899px = phone). Both use the same node code, so ids, labels and links match.
The apps stage sits in the pipeline: GitHub -> 앱 -> PR -> CI -> 머지 -> 배포 -> 메인 CI.
The five stages after the apps panel sit on a row under it (same on desktop and phone).

Top to bottom is rank: 주인 -> 대장 -> 운영 -> 에이전트 -> 저장소·배포.
Questions go 에르메스 (1차, in FIXER) -> 미우 (1차 처리, free) -> 루시 (최종 판단) -> 용용; a PR the merge rules hold back becomes such a question.
Agents = the fixed list below + every agent of the home cards (same data source), deduplicated by name.
"""

from html import escape

from markupsafe import Markup

from . import flow
from .avatars import avatar_url
from .icons import ICONS, NAV_ICONS

W = 960
GUT = 96                 # left gutter for the tier labels
RIGHT = 952              # right edge of the content
CX = (GUT + RIGHT) // 2  # centre line of the chain of command
TIER_ORDER = ("주인", "대장", "운영", "에이전트", "저장소·배포")
TIER_LABELS = TIER_ORDER
COLS_PER_ROW, PITCH, ROW_H = 5, 80, 96
DIV_W = 56               # the one-way divider between the two agent panels

# (ident, label, role). ident is the data-node used for the glow.
# rebecca and talia are Lucy's subagents and bato is motoko's; they have no token, so they stay fixed nodes.
FIXED_PERSONAL = (
    ("lara", "라라", "코딩 · claude-hook"), ("v", "V", "에이전트 V"),
    ("talia", "탈리아", "루시의 서브에이전트 · 집 PC · 메일 · 일정"), ("kiwi", "키위", "코딩 · GitHub"),
    ("rebecca", "레베카", "루시의 서브에이전트 · Grok Bot"),
)
FIXED_COMPANY = (
    ("motoko", "모토코", "회사 코딩"), ("bato", "바토", "모토코의 서브에이전트 · GBrain 노트 전달"),
)
PINNED = {"lara": "personal", "motoko": "company"}  # lane agents: a GBrain group never moves them
LEADERSHIP = {"lucy", "tachikoma"}  # shown in their own tiers, never as worker nodes
LEADERSHIP_NODES = {"muse", "hermes"}  # fixed leadership nodes (미우, 에르메스): a GBrain token with their name is the same agent

# Count badges: sub id -> (node, corner). Same ids as before, so the poll script keeps working.
LARA_ARCS_MAX = 6
SUBS = {"lara-use": ("lara", "br"), "lucy-use": ("lucy", "br"),
        "miu-use": ("miu", "br"), "inbox-q": ("inbox", "tr"), "confirm-n": ("you", "tr"), "hermes-q": ("hermes", "tr")}
# Every fixed node opens a FIXER page. /events has no pr or deploy tag in the code, so those two open the whole list.
LINKS = {"you": "/questions?to=owner", "tasks": "/inbox", "inbox": "/questions", "docs": "/events", "hermes": "/hermes", "miu": "/questions?to=muse",
         "usage": "/usage", "repo": "/repos", "pr": "/events", "ci": "/events", "merge": "/events", "deploy": "/events", "mainci": "/events"}


def _ident(name: str) -> str:
    n = " ".join(name.split())
    return flow.canon(n) or n.casefold()


def agent_groups(state: dict) -> tuple[list[tuple], list[tuple]]:
    """(personal, company) lists of (ident, label, role). One node per agent, placed by its GBrain group.

    The personal view may show company agents; the company panel never gets a personal agent
    (an agent with no or an unknown group is personal)."""
    groups = {}
    for a in state.get("agents", []):
        ident = _ident(a["name"])
        if a.get("group") and ident not in groups:
            groups[ident] = a["group"]
    personal, company, seen = [], [], set(LEADERSHIP) | LEADERSHIP_NODES
    for home, items in (("personal", FIXED_PERSONAL), ("company", FIXED_COMPANY)):
        for ident, label, role in items:
            seen.add(ident)
            where = PINNED.get(ident) or groups.get(ident) or home
            (company if where == "company" else personal).append((ident, label, role))
    for a in state.get("agents", []):
        ident = _ident(a["name"])
        if ident in seen:
            continue
        seen.add(ident)
        (company if a.get("group") == "company" else personal).append((ident, a["name"], a.get("profile_summary") or ""))
    return personal, company


def stub_cards(state: dict) -> list[tuple]:
    """Agent nodes without a home card get a plain card (ident, label, role), so every clickable node opens something."""
    have = {_ident(a["name"]) for a in state.get("agents", [])}
    personal, company = agent_groups(state)
    return [(i, l, r, g) for g, items in (("personal", personal), ("company", company)) for i, l, r in items if i not in have]


def _icon(name: str, cx: float, cy: float, size: float, color: str = "currentColor") -> str:
    s = size / 24
    return (f'<g transform="translate({cx - size / 2:g},{cy - size / 2:g}) scale({s:g})" fill="none" stroke="{color}" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</g>')


def _wrap(label: str, per: int = 6) -> list[str]:
    """Split an agent name into at most 2 lines. Hangul counts 1, other letters .6. One Latin word stays on one line
    (a little wider than per, or cut with an ellipsis). Only a very long name gets an ellipsis."""
    def w(t: str) -> float:
        return sum(1 if ord(c) > 0x2E80 else .6 for c in t)
    if w(label) <= per:
        return [label]
    words = label.split()
    if len(words) == 1 and all(ord(c) <= 0x2E80 for c in label):  # one Latin word: never split it mid-word
        lim = per * 1.25
        return [label] if w(label) <= lim else [label[:int(lim / .6) - 1] + "…"]
    if len(words) > 1:
        for k in range(1, len(words)):
            a, b = " ".join(words[:k]), " ".join(words[k:])
            if w(a) <= per + 1 and w(b) <= per + 1:
                return [a, b]
    out, cur = [], ""
    for ch in label:
        if w(cur + ch) > per and cur:
            out.append(cur)
            cur = ""
        cur += ch
    out.append(cur)
    if len(out) > 2:
        out = [out[0], out[1][:-1] + "…"]
    return out


class _Svg:
    def __init__(self, glow: set[str], subs: dict[str, str], active: set[str] = frozenset(), wait: set[str] = frozenset(),
                 err: set[str] = frozenset(), sfx: str = "", badge_r: int = 11):
        self.glow, self.subs, self.active, self.wait, self.err = glow, subs, active, wait, err
        self.sfx, self.badge_r = sfx, badge_r  # sfx keeps the ids of the second (phone) SVG unique
        self.hot = {flow.EDGE_TO[e] for e in active if e in flow.EDGE_TO}  # nodes at the end of an active edge
        self.body: list[str] = []
        self.open = False

    def tier(self, i: int) -> None:
        """Start the group of tier i. The CSS staggers the groups from top to bottom."""
        self.finish()
        self.body.append(f'<g class="tg" style="--i:{i}" data-tier="{i}">')
        self.open = True

    def finish(self) -> None:
        if self.open:
            self.body.append("</g>")
            self.open = False

    def edge(self, eid: str, d: str, color: str, arrow: bool = False, cls: str = "") -> None:
        """One edge: an idle line and a pulse path. Only an .active edge moves (CSS), so an idle diagram has no motion."""
        mark = f' marker-end="url(#ah{self.sfx})"' if arrow else ""
        act = " active" if eid in self.active else ""
        self.body.append(f'<g id="{eid}{self.sfx}" class="eg{act}" data-edge="{eid}" style="--ec:var(--{color})">'
                         f'<path class="edge {cls}"{mark} d="{d}"/><path class="pulse" pathLength="100" d="{d}"/></g>')

    def node(self, key: str, cx: float, cy: float, size: float, icon: str, label: str, tier: int, *,
             tip: str = "", kind: str = "", side: str = "", role: str = "", accent: str = "",
             agent: str = "", href: str = "", wrap: bool = False, contact: dict | None = None,
             hw: float = 0, hh: float = 0, wrap_per: int = 6, avatar: str = "", round_: bool = False, hy: float = 0) -> None:
        on = " on" if key in self.glow else ""
        on += " hot" if key in self.hot else ""
        on += " err" if key in self.err else (" wait" if key in self.wait else "")
        acc = f" {accent}" if accent else ""
        tip = tip or label
        if contact is not None:  # agent node: freshness variable, dashed ring when there is no record, tooltip line
            tip = f"{label}\n{tip}\n{contact['last_contact_text']}"
            acc += " nofresh" if contact["contact_none"] else ""
        run = 0
        if key == "lara":  # running-task count: rotating arcs (decorative) + text in the tooltip and aria-label
            run = int(self.subs.get("lara-run") or 0)
            tip += f"\n실행 중 작업 {run}개" if run else ""
        name = f"{label} · {tip}" if tip != label else label
        fr = f' style="--fresh:{contact["freshness"]:g}"' if contact is not None else ""
        if agent:  # clickable: opens the agent card
            out = [f'<g class="node t{tier} {kind}{acc}{on} clickable" data-node="{escape(key)}" data-agent="{escape(agent)}"{fr} '
                   f'tabindex="0" role="button" aria-expanded="false" aria-label="{escape(name)} 카드 보기">']
        elif href:  # a link to a FIXER page
            out = [f'<a href="{escape(href)}" aria-label="{escape(name)} 열기"><g class="node t{tier} {kind}{acc}{on}" data-node="{escape(key)}">']
        else:
            out = [f'<g class="node t{tier} {kind}{acc}{on}" data-node="{escape(key)}">']
        out.append('<g class="lift">')
        out.append(f"<title>{escape(tip)}</title>")
        hw = hw or max(size, 56)  # tap area: width hw, from hw/2 above the centre down to the label
        out.append(f'<rect class="hit" x="{cx - hw / 2:g}" y="{hy or cy - hw / 2:g}" width="{hw:g}" height="{hh or hw + 30:g}" fill="transparent"/>')
        if key == "lara":  # sibling drawn just before the node (not nested: the node group's first </g> must still follow the "sq" circle)
            self.body.append(self.lara_arcs(cx, cy, size / 2 + 7, run))
        if kind == "agent" or round_:  # agent icons are circles
            out.append(f'<circle class="sq" cx="{cx:g}" cy="{cy:g}" r="{size / 2:g}" fill="url(#nf{self.sfx})"/>')
        else:
            out.append(f'<rect class="sq" x="{cx - size / 2:g}" y="{cy - size / 2:g}" width="{size}" height="{size}" rx="{size // 3.2:g}" fill="url(#nf{self.sfx})"/>')
        ic = _icon(icon, cx, cy, size * .5)
        out.append(ic.replace("<g ", '<g class="aic" ', 1) if contact is not None else ic)
        pic = avatar_url(avatar or agent)
        if pic:  # round picture over the icon; if it fails to load, it is removed and the icon shows
            cid = f"av-{key}{self.sfx}"
            out.append(f'<clipPath id="{escape(cid)}"><circle cx="{cx:g}" cy="{cy:g}" r="{size / 2 - 1.5:g}"/></clipPath>'
                       f'<image class="avatar" href="{pic}" x="{cx - size / 2:g}" y="{cy - size / 2:g}" width="{size:g}" height="{size:g}" '
                       f'preserveAspectRatio="xMidYMid slice" clip-path="url(#{escape(cid)})" loading="lazy" '
                       f'onerror="this.remove()"><title>{escape(label)}</title></image>')
        if side == "l":  # text to the left (right-aligned), for a node at the right edge
            out.append(f'<text class="nlabel big" x="{cx - size / 2 - 14:g}" y="{cy - (2 if role else -5):g}" text-anchor="end">{escape(label)}</text>')
            if role:
                out.append(f'<text class="nsub" x="{cx - size / 2 - 14:g}" y="{cy + 16:g}" text-anchor="end">{escape(role)}</text>')
        elif side:  # text to the right of the node (top tiers: keeps the vertical line clear)
            out.append(f'<text class="nlabel big" x="{cx + size / 2 + 14:g}" y="{cy - (2 if role else -5):g}">{escape(label)}</text>')
            if role:
                out.append(f'<text class="nsub" x="{cx + size / 2 + 14:g}" y="{cy + 16:g}">{escape(role)}</text>')
        else:
            ly = cy + size / 2 + 15
            lines = _wrap(label, wrap_per) if wrap else [label]
            for n, line in enumerate(lines):
                out.append(f'<text class="nlabel" x="{cx:g}" y="{ly + n * 13:g}" text-anchor="middle">{escape(line)}</text>')
            if role:
                out.append(f'<text class="nsub" x="{cx:g}" y="{ly + len(lines) * 13:g}" text-anchor="middle">{escape(role)}</text>')
        for sid, (n, corner) in SUBS.items():
            if n != key:
                continue
            bx = cx + size / 2 - 2
            by = cy - size / 2 + 2 if corner == "tr" else cy + size / 2 - 2
            text = self.subs.get(sid, "")
            out.append(f'<g class="sub{"" if text else " off"}" data-sub="{sid}"><circle cx="{bx:g}" cy="{by:g}" r="{self.badge_r}"/>'
                       f'<text x="{bx:g}" y="{by + 3.5:g}" text-anchor="middle">{escape(text)}</text></g>')
        out.append("</g></g></a>" if href and not agent else "</g></g>")
        self.body.append("".join(out))

    def lara_arcs(self, cx: float, cy: float, r: float, run: int) -> str:
        """Arcs on one circle, one per running task (max 6). One group per count 1..6; the page script shows the matching one."""
        shown = min(run, LARA_ARCS_MAX)
        out = []
        for n in range(1, LARA_ARCS_MAX + 1):
            ln = min(20, 50 / n)  # percent of the circle: Tachikoma-like for 1, shorter so the gaps stay visible for more
            arcs = "".join(f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}" pathLength="100" stroke-dasharray="{ln:g} {100 - ln:g}" '
                           f'transform="rotate({i * 360 / n:g} {cx:g} {cy:g})"/>' for i in range(n))
            out.append(f'<g class="larc{" on" if n == shown else ""}" data-n="{n}" aria-hidden="true">{arcs}</g>')
        return "".join(out)

    def tier_label(self, tier: int, y: float) -> None:
        self.body.append(f'<text class="tier t{tier}" x="8" y="{y:g}">{escape(TIER_ORDER[tier])}</text>'
                         f'<line class="tline t{tier}" x1="8" y1="{y + 7:g}" x2="{GUT - 14}" y2="{y + 7:g}"/>')

    def panel(self, x: float, y: float, w: float, h: float, title: str, icon: str, cls: str, href: str = "") -> None:
        head = (_icon(icon, x + 22, y + 21, 15, "currentColor").replace("<g ", f'<g class="pic {cls}" ', 1)
                + f'<text class="ptitle {cls}" x="{x + 38:g}" y="{y + 26:g}">{escape(title)}</text>')
        if href:  # the title opens the header tab of the same name
            head = f'<a href="{escape(href)}" aria-label="{escape(title)} 보기">{head}</a>'
        self.body.append(f'<rect class="panel {cls}" x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="18" fill="url(#pf{self.sfx})"/>' + head)


NO_CONTACT = {"freshness": flow.FRESH_NONE, "contact_none": True, "last_contact_text": "마지막 접속 기록 없음"}


def _group(svg: _Svg, x: float, y: float, w: float, rows: int, title: str, cls: str, items: list[tuple], href: str = "",
           contacts: dict | None = None, *, cols: int = COLS_PER_ROW, pitch: float = PITCH, row_h: float = ROW_H,
           head: float = 40, size: float = 52, dy: float = 28, phone: bool = False, h: float = 0) -> None:
    """One agent panel. Desktop and phone differ only by the numbers (cols, pitch, row_h, head, size, dy)."""
    h = h or head + rows * row_h
    svg.panel(x, y, w, h, title, "user" if cls == "personal" else "building-2", cls, href)
    x0 = x + (w - cols * pitch) / 2 + pitch / 2
    for i, (ident, label, role) in enumerate(items):
        r, c = divmod(i, cols)
        extra = dict(hw=pitch, hh=row_h, wrap_per=4) if phone else {}
        svg.node(ident, x0 + c * pitch, y + head + r * row_h + dy, size, "bot", label, 3, tip=role or label,
                 kind="agent", accent=cls, agent=ident, wrap=True,
                 contact=(contacts or {}).get(ident, NO_CONTACT), **extra)


APPS_SHOW = {"desktop": 12, "phone": 4}  # chips before the +N chip


# Pipeline stages after the apps panel: (node, icon, label, tooltip). Edge i joins stage i and i+1.
PIPE = (
    ("pr", "git-pull-request", "PR", "GitHub PR · CI 통과·충돌 없으면 FIXER가 병합 · 일지 열기"),
    ("ci", "flask-conical", "CI", "PR의 CI 확인 중 · 통과해야 병합 · 일지 열기"),
    ("merge", "git-merge", "머지", "CI 통과 뒤 FIXER가 PR 병합 · 일지 열기"),
    ("deploy", "rocket", "배포", "nas-runner · 병합 뒤 NAS 배포 · 일지 열기"),
    ("mainci", "shield-check", "메인 CI", "병합 뒤 main 브랜치 CI 확인 · 일지 열기"),
)
PIPE_EDGES = ("edge-pr-ci", "edge-ci-merge", "edge-merge-deploy", "edge-deploy-mainci")


def _clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[:n - 1] + "…"


def apps_chips(svg: _Svg, state: dict, x: float, y: float, w: float, *, cols: int, cw: float, pitch: float, ch: float,
               head: float, show: int, clip: int, tail: float = 0) -> tuple[int, float]:
    """The apps stage: a panel with one chip for each app. Return (rows, panel height).

    An active app (running task or open PR) has --app-active:1 (bright, glow). An idle app has 0 (dim).
    More apps than `show`: the most active ones first (the list is sorted) and a +N chip to /repos."""
    apps = state.get("apps", [])
    items = apps[:show]
    more = len(apps) - len(items) + int(state.get("apps_more", 0))
    n = len(items) + (1 if more > 0 else 0)
    rows = max(1, -(-n // cols))
    h = head + rows * pitch + 4
    svg.panel(x, y, w, h, "앱", "layout-grid", "apps")
    x0 = x + (w - (cols * cw + (cols - 1) * 4)) / 2
    if not n:
        svg.body.append(f'<text class="nsub" x="{x + w / 2:g}" y="{y + head + pitch / 2 + 4:g}" text-anchor="middle">저장소 목록 없음</text>')
    cells = [(a["name"], a["url"], a["active"], a["repo"]) for a in items]
    if more > 0:
        cells.append((f"+{more}", "/repos", False, ""))
    for i, (name, url, act, repo) in enumerate(cells):
        r, c = divmod(i, cols)
        cx0, cy = x0 + c * (cw + 4), y + head + r * pitch + pitch / 2
        label = _clip(name, clip)
        tip = (f"{repo} · 작업 중" if act else f"{repo} · 대기") if repo else f"앱 {more}개 더 · 저장소 목록 열기"
        cls = "node app" + (" live" if act else "") + (" more" if not repo else "")
        body = (f'<g class="{cls}" data-node="app" data-repo="{escape(repo)}" style="--app-active:{int(act)}"><g class="lift">'
                f'<title>{escape(tip)}</title><rect class="hit" x="{cx0 - 2:g}" y="{cy - pitch / 2:g}" width="{cw + 4:g}" height="{pitch + (tail if r == rows - 1 else 0):g}" fill="transparent"/>'
                f'<rect class="sq" x="{cx0 + 1:g}" y="{cy - ch / 2:g}" width="{cw - 2:g}" height="{ch:g}" rx="{ch / 2:g}" fill="url(#nf{svg.sfx})"/>'
                + ('' if not repo else f'<circle class="adot" cx="{cx0 + 12:g}" cy="{cy:g}" r="4"/>')
                + f'<text class="nlabel app" x="{cx0 + (22 if repo else cw / 2):g}" y="{cy + 4.5:g}"'
                + ('' if repo else ' text-anchor="middle"') + f'>{escape(label)}</text></g></g>')
        if url:
            ext = "" if url.startswith("/") else ' target="_blank" rel="noopener noreferrer"'
            body = f'<a href="{escape(url)}"{ext} aria-label="{escape(repo or label)} 열기">{body}</a>'
        svg.body.append(body)
    return rows, h


def _defs(sfx: str = "") -> str:
    return (f'<defs><linearGradient id="pf{sfx}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="var(--surface-2)" stop-opacity=".9"/>'
            '<stop offset="1" stop-color="var(--surface)" stop-opacity=".9"/></linearGradient>'
            f'<radialGradient id="nf{sfx}" cx=".5" cy=".5" r=".7"><stop offset="0" stop-color="var(--neon-cyan)" stop-opacity=".18"/>'
            '<stop offset="1" stop-color="var(--neon-cyan)" stop-opacity=".03"/></radialGradient>'
            f'<marker id="ah{sfx}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">'
            '<path d="M0,0 L8,4 L0,8 z" fill="var(--muted)"/></marker></defs>')


def _layout(state: dict, glow: set[str], subs: dict[str, str]) -> str:
    active = set(state.get("active_edges", ()))
    svg = _Svg(glow, subs, active, set(state.get("wait_nodes", ())), set(state.get("error_nodes", ())))
    personal, company = agent_groups(state)
    contacts = {_ident(a["name"]): a for a in state.get("agents", []) if "freshness" in a}

    # tier 0: 주인 (largest node, yellow neon)
    svg.tier(0)
    c0 = 50
    svg.tier_label(0, 14)
    svg.node("you", CX, c0, 78, "user", "YongJin (너)", 0, tip="주인 · 용용이 답할 질문 보기", side="r", role="주인", kind="owner", href=LINKS["you"])
    svg.node("usage", RIGHT - 40, c0, 52, NAV_ICONS["usage"], "추이", 2, tip="한도 사용량 추이 보기", kind="ops", href=LINKS["usage"])
    # tier 1: 대장
    svg.tier(1)
    c1 = 176
    svg.tier_label(1, 128)
    svg.edge("edge-you-lucy", f"M{CX},{c0 + 40} V{c1 - 34}", "neon-yellow", arrow=True)
    svg.node("lucy", CX, c1, 64, "bot", "루시", 1, tip="대장 · 최종 판단, 작업 지시 · 카드 보기", side="r", role="대장 · 최종 판단", kind="lead", agent="lucy", round_=True)
    svg.node("miu", 770, c1, 56, "bot", "미우", 1, tip="뮤즈 · 1차 처리 · 미우가 답할 질문 보기", role="뮤즈 · 1차 처리", side="r", kind="lead", href=LINKS["miu"], avatar="muse", round_=True)
    svg.body.append(f'<g class="crown">{_icon("crown", CX + 28, c1 - 30, 18, "currentColor")}</g>')
    # tier 2: 운영 (FIXER panel)
    svg.tier(2)
    fy, fh = 246, 142
    svg.tier_label(2, fy + 12)
    svg.edge("edge-lucy-fixer", f"M{CX},{c1 + 34} V{fy}", "neon-magenta", arrow=True)
    svg.panel(GUT, fy, RIGHT - GUT, fh, "FIXER", "wrench", "ops neon")
    ny = fy + 40 + 28
    for key, cx, ic, label, tip in (("tasks", 190, NAV_ICONS["tasks"], "작업함", "작업함 · 작업 목록 열기"),
                                    ("inbox", 300, NAV_ICONS["questions"], "질문함", "질문함 · 질문 목록 열기"),
                                    ("docs", 410, NAV_ICONS["docs"], "문서함", "문서함 · 일지와 문서 열기")):
        svg.node(key, cx, ny, 56, ic, label, 2, tip=tip, kind="ops", href=LINKS[key])
    svg.body.append(f'<line class="vsep" x1="482" y1="{fy + 36}" x2="482" y2="{fy + fh - 14}"/>')
    svg.node("tachi", 600, ny, 56, "signpost", "타치코마", 2, tip="FIXER 안의 스케줄러(디스패처) · 카드 보기", kind="dispatch",
             agent="tachikoma", role="디스패처", round_=True)
    svg.node("hermes", 770, ny, 56, NAV_ICONS["hermes"], "에르메스", 2, tip="질문 1차 답변(무료 LLM). 못 풀면 미우에게 · 열기",
             kind="ops", href=LINKS["hermes"], role="1차 응답", avatar="hermes", round_=True)
    # a PR the merge rules hold back: Hermes asks 미우 first; 미우 works with FIXER and escalates to 루시
    svg.edge("edge-review", f"M770,{ny - 32} V{c1 + 30}", "neon-yellow", arrow=True)
    svg.edge("edge-miu-fixer", f"M752,{c1 + 22} V{fy}", "neon-green", arrow=True)
    svg.edge("edge-miu-lucy", f"M742,{c1} H716 V{c1 + 28} H{CX + 26}", "neon-green", arrow=True)
    svg.body.append(f'<text class="nsub elabel" x="632" y="{c1 + 44}" text-anchor="middle">에스컬레이션</text>')
    svg.body.append(f'<circle class="spin{" on" if active & {"edge-tachi-personal", "edge-tachi-company"} else ""}" cx="600" cy="{ny}" r="35"/>')
    # tier 3: 에이전트 (two panels of the same rank, one-way divider between them)
    svg.tier(3)
    py = fy + fh + 30
    rows = max(1, -(-len(personal) // COLS_PER_ROW), -(-len(company) // COLS_PER_ROW))
    ph = 40 + rows * ROW_H
    pw = (RIGHT - GUT - DIV_W) / 2
    px2 = GUT + pw + DIV_W
    svg.tier_label(3, py + 12)
    pcx, ccx = GUT + pw / 2, px2 + pw / 2
    svg.edge("edge-tachi-personal", f"M{pcx:g},{fy + fh} V{py}", "lane-personal", arrow=True, cls="personal")
    svg.edge("edge-tachi-company", f"M{ccx:g},{fy + fh} V{py}", "lane-company", arrow=True, cls="company")
    _group(svg, GUT, py, pw, rows, "개인", "personal", personal, "/inbox?l=personal", contacts)
    _group(svg, px2, py, pw, rows, "회사", "company", company, "/inbox?l=company", contacts)
    dx = GUT + pw + DIV_W / 2
    shield = _icon("shield", dx, py + 30, 22, "currentColor").replace("<g ", '<g class="shield" ', 1)
    svg.body.append(f'<g class="oneway"><title>회사 → 개인 열람 불가 · 회사 쪽에서는 개인 작업·저장소를 볼 수 없음</title>'
                    f'<line class="vdiv" x1="{dx:g}" y1="{py + 8}" x2="{dx:g}" y2="{py + ph - 8}"/>{shield}'
                    f'<text class="owlabel" transform="translate({dx + 4:g},{py + ph / 2 + 22:g}) rotate(-90)" text-anchor="middle">'
                    f'회사 → 개인 열람 불가</text></g>')
    # tier 4: GitHub -> 앱 -> PR -> CI -> 머지 -> 배포 -> 메인 CI (the apps stage is a panel of chips between GitHub and PR)
    svg.tier(4)
    ay = py + ph + 44
    all_apps = state.get("apps", [])
    n_apps = min(len(all_apps), APPS_SHOW["desktop"]) + (1 if len(all_apps) > APPS_SHOW["desktop"] else 0)
    ah = 40 + max(1, -(-n_apps // 5)) * 32 + 4
    ry = ay + ah / 2
    svg.tier_label(4, ay + 12)
    gx, apx, apw = 124, 180, 520
    pry = ay + ah + 56  # the five stages sit on a row under the apps panel
    xs = [230 + 130 * i for i in range(len(PIPE))]
    svg.edge("edge-agents-repo", f"M{pcx:g},{py + ph} V{ay - 16:g} H{gx:g} V{ry - 30:g}", "lane-personal", arrow=True, cls="personal")
    svg.edge("edge-agents-repo-company", f"M{ccx:g},{py + ph} V{ay - 16:g} H{gx:g}", "lane-company", cls="company")
    svg.node("repo", gx, ry, 56, NAV_ICONS["repo"], "GitHub", 4, tip="GitHub 레포 · 저장소 설정 열기", kind="repo", href=LINKS["repo"])
    apps_chips(svg, state, apx, ay, apw, cols=5, cw=96, pitch=32, ch=26, head=40, show=APPS_SHOW["desktop"], clip=12)
    for (key, icon, label, tip), x in zip(PIPE, xs):
        svg.node(key, x, pry, 56, icon, label, 4, tip=tip, kind="repo", href=LINKS[key])
    svg.edge("edge-repo-app", f"M{gx + 34:g},{ry:g} H{apx - 2}", "neon-cyan", arrow=True)
    svg.edge("edge-app-pr", f"M{xs[0]},{ay + ah} V{pry - 34:g}", "neon-cyan", arrow=True)
    for eid, x0, x1 in zip(PIPE_EDGES, xs, xs[1:]):
        svg.edge(eid, f"M{x0 + 34},{pry:g} H{x1 - 34}", "neon-cyan", arrow=True)
    # progress bar under the deploy node: slides only while a deploy runs
    dpx = xs[3]
    svg.body.append(f'<g class="dbar{" on" if "edge-merge-deploy" in active else ""}"><rect class="dtrack" x="{dpx - 24:g}" y="{pry + 32:g}" width="48" height="3" rx="1.5"/>'
                    f'<rect class="dfill" x="{dpx - 24:g}" y="{pry + 32:g}" width="16" height="3" rx="1.5"/></g>')
    svg.finish()
    height = pry + 56 + 8
    head = (f'<svg class="flowsvg" viewBox="0 0 {W} {height:g}" xmlns="http://www.w3.org/2000/svg" role="group" '
            'aria-label="FIXER 작업 흐름 · 지휘 체계" preserveAspectRatio="xMidYMid meet">' + _defs())
    return head + "".join(svg.body) + "</svg>"


APP_PITCH = 58    # phone app chips: tap area 58 high (44 CSS px at 360 px wide)
PW = 400          # phone viewBox width
P_COLS = 6        # agent columns over both groups on the phone (the split follows the group sizes)
P_PITCH, P_DIV = 58, 16
P_ROW = 78


def _phone_cols(n_p: int, n_c: int) -> tuple[int, int]:
    """Split P_COLS between the two groups so the panels have the fewest rows (tie: nearest to an even split)."""
    best = min(range(2, P_COLS - 1), key=lambda cp: (max(-(-n_p // cp), -(-n_c // (P_COLS - cp))), abs(cp - P_COLS / 2)))
    return best, P_COLS - best


def _layout_phone(state: dict, glow: set[str], subs: dict[str, str]) -> str:
    """Compact phone layout (400 wide). Same nodes, ids, links and data as the desktop layout, tighter and smaller.

    Rank by size: 주인 56 > 대장 48 > 운영 44 > 에이전트 40. Tap areas are 44 CSS px or more at 393 px width and up."""
    active = set(state.get("active_edges", ()))
    svg = _Svg(glow, subs, active, set(state.get("wait_nodes", ())), set(state.get("error_nodes", ())), sfx="-m", badge_r=14)
    personal, company = agent_groups(state)
    contacts = {_ident(a["name"]): a for a in state.get("agents", []) if "freshness" in a}
    cx = 44
    svg.tier(0)
    svg.node("you", cx, 36, 56, "user", "YongJin (너)", 0, tip="주인 · 용용이 답할 질문 보기", side="r", role="주인", kind="owner", href=LINKS["you"], hw=58, hh=80)
    svg.node("usage", 356, 36, 44, NAV_ICONS["usage"], "추이", 2, tip="한도 사용량 추이 보기", kind="ops", href=LINKS["usage"], hw=58, hh=80)
    svg.tier(1)
    c1 = 116
    svg.edge("edge-you-lucy", f"M{cx},64 V{c1 - 29}", "neon-yellow", arrow=True)
    svg.node("lucy", cx, c1, 48, "bot", "루시", 1, tip="대장 · 최종 판단, 작업 지시 · 카드 보기", side="r", role="대장 · 최종 판단", kind="lead", agent="lucy", round_=True, hw=58, hh=64)
    svg.node("miu", 300, c1, 44, "bot", "미우", 1, tip="뮤즈 · 1차 처리 · 미우가 답할 질문 보기", role="뮤즈 · 1차 처리", side="l", kind="lead", href=LINKS["miu"], avatar="muse", hw=58, hh=64, round_=True)
    svg.body.append(f'<g class="crown">{_icon("crown", cx + 24, c1 - 24, 16, "currentColor")}</g>')
    svg.tier(2)
    fy, fh = 176, 104
    svg.edge("edge-lucy-fixer", f"M{cx},{c1 + 24} V{fy}", "neon-magenta", arrow=True)
    svg.panel(8, fy, 384, fh, "FIXER", "wrench", "ops neon")
    ny = fy + 56
    # tap areas side by side with no gap (each at least 44 CSS px wide at 360 px): 15-81, 81-143, 143-209, then the tachikoma 209-315 and hermes 315-373
    for key, x, ic, label, tip, hw in (("tasks", 48, NAV_ICONS["tasks"], "작업함", "작업함 · 작업 목록 열기", 66),
                                       ("inbox", 112, NAV_ICONS["questions"], "질문함", "질문함 · 질문 목록 열기", 62),
                                       ("docs", 176, NAV_ICONS["docs"], "문서함", "문서함 · 일지와 문서 열기", 66)):
        svg.node(key, x, ny, 44, ic, label, 2, tip=tip, kind="ops", href=LINKS[key], hw=hw, hh=76)
    svg.body.append(f'<line class="vsep" x1="214" y1="{fy + 36}" x2="214" y2="{fy + fh - 12}"/>')
    svg.node("tachi", 262, ny, 44, "signpost", "타치코마", 2, tip="FIXER 안의 스케줄러(디스패처) · 카드 보기", kind="dispatch",
             agent="tachikoma", hw=106, hh=76, round_=True)
    svg.node("hermes", 344, ny, 44, NAV_ICONS["hermes"], "에르메스", 2, tip="질문 1차 답변(무료 LLM). 못 풀면 미우에게 · 열기",
             kind="ops", href=LINKS["hermes"], hw=58, hh=76, avatar="hermes", round_=True)
    svg.edge("edge-review", f"M344,{ny - 26} V{c1} H324", "neon-yellow", arrow=True)
    svg.edge("edge-miu-fixer", f"M294,{c1 + 22} V{fy}", "neon-green", arrow=True)
    svg.edge("edge-miu-lucy", f"M280,{c1 + 11} V{c1 + 34} H58 V{c1 + 22}", "neon-green", arrow=True)
    svg.body.append(f'<text class="nsub elabel" x="170" y="{c1 + 54}" text-anchor="middle">에스컬레이션</text>')
    svg.body.append(f'<circle class="spin{" on" if active & {"edge-tachi-personal", "edge-tachi-company"} else ""}" cx="262" cy="{ny}" r="29"/>')
    # tier 3: agents. The two groups keep the same rank and the one-way divider.
    svg.tier(3)
    py = fy + fh + 22
    cp, cc = _phone_cols(len(personal), len(company))
    head = 40  # room for the count badge of the first row under the panel title
    rp, rc = max(1, -(-len(personal) // cp)), max(1, -(-len(company) // cc))
    php, phc = head + rp * P_ROW, head + rc * P_ROW  # each panel only as tall as its own rows
    cap = 50                                         # one-way caption under the company panel
    ph = max(php, phc + cap)
    wp, wc = cp * P_PITCH + 8, cc * P_PITCH + 8
    x0 = (PW - wp - wc - P_DIV) / 2
    px2 = x0 + wp + P_DIV
    pcx, ccx = x0 + wp / 2, px2 + wc / 2
    cex = px2 + wc - 8  # the company line leaves at the right, clear of the caption
    svg.edge("edge-tachi-personal", f"M{pcx:g},{fy + fh} V{py}", "lane-personal", arrow=True, cls="personal")
    svg.edge("edge-tachi-company", f"M{ccx:g},{fy + fh} V{py}", "lane-company", arrow=True, cls="company")
    kw = dict(row_h=P_ROW, head=head, size=40, dy=22, pitch=P_PITCH, phone=True)
    _group(svg, x0, py, wp, rp, "개인", "personal", personal, "/inbox?l=personal", contacts, cols=cp, h=php, **kw)
    _group(svg, px2, py, wc, rc, "회사", "company", company, "/inbox?l=company", contacts, cols=cc, h=phc, **kw)
    dx = x0 + wp + P_DIV / 2
    tx, ty = px2 + (wc - 16) / 2 - 2, py + phc + 18  # caption: shield + two short lines, left of the company line
    shield = _icon("shield", tx - 40, ty + 2, 16, "currentColor").replace("<g ", '<g class="shield" ', 1)
    svg.body.append(f'<g class="oneway"><title>회사 → 개인 열람 불가 · 회사 쪽에서는 개인 작업·저장소를 볼 수 없음</title>'
                    f'<line class="vdiv" x1="{dx:g}" y1="{py + 8}" x2="{dx:g}" y2="{py + php - 8}"/>{shield}'
                    f'<text class="owlabel" x="{tx:g}" y="{ty:g}" text-anchor="middle">회사→개인</text>'
                    f'<text class="owlabel" x="{tx:g}" y="{ty + 15:g}" text-anchor="middle">열람 불가</text></g>')
    # tier 4: GitHub -> 앱 -> PR -> CI -> 머지 -> 배포 -> 메인 CI. GitHub left of the apps panel, the five stages in a row under it.
    svg.tier(4)
    ay = py + ph + 30
    all_apps = state.get("apps", [])
    shown = min(len(all_apps), APPS_SHOW["phone"]) + (1 if len(all_apps) > APPS_SHOW["phone"] else 0)
    ah = 30 + max(1, -(-shown // 2)) * APP_PITCH + 4
    gy, gx = ay + 56, cx
    svg.edge("edge-agents-repo", f"M{pcx:g},{py + php} V{ay - 14} H{gx} V{gy - 24}", "lane-personal", arrow=True, cls="personal")
    # the company line joins the personal one where it turns, so the two never lie on top of each other
    svg.edge("edge-agents-repo-company", f"M{cex:g},{py + phc} V{ay - 14} H{pcx:g}", "lane-company", cls="company")
    svg.node("repo", gx, gy, 44, NAV_ICONS["repo"], "GitHub", 4, tip="GitHub 레포 · 저장소 설정 열기", kind="repo", href=LINKS["repo"], hw=60, hh=76)
    # two columns of low chips: whole repo names fit, the panel stays about as tall as three columns of tall chips
    apps_chips(svg, state, 88, ay, 300, cols=2, cw=140, pitch=APP_PITCH, ch=26, head=30, show=APPS_SHOW["phone"], clip=17, tail=12)
    svg.edge("edge-repo-app", f"M{gx + 24},{gy} H86", "neon-cyan", arrow=True)
    pry = ay + ah + 46
    # one row of five under the panel; tap areas meet edge to edge (18-94-170-238-314-398), the 4th flush with the chip above it
    cuts = [18, 94, 170, 238, 314, 398]
    xs = [(c0 + c1_) / 2 for c0, c1_ in zip(cuts, cuts[1:])]
    for (key, icon, label, tip), x, c0, c1_ in zip(PIPE, xs, cuts, cuts[1:]):
        svg.node(key, x, pry, 40, icon, label, 4, tip=tip, kind="repo", href=LINKS[key], hw=c1_ - c0, hh=76, hy=pry - 38)
    svg.edge("edge-app-pr", f"M106,{ay + ah} V{ay + ah + 12} H{xs[0]} V{pry - 22}", "neon-cyan", arrow=True)
    for eid, x0, x1 in zip(PIPE_EDGES, xs, xs[1:]):
        svg.edge(eid, f"M{x0 + 22},{pry} H{x1 - 22}", "neon-cyan", arrow=True)
    svg.finish()
    height = pry + 56
    head = (f'<svg class="flowsvg phone" viewBox="0 0 {PW} {height:g}" xmlns="http://www.w3.org/2000/svg" role="group" '
            'aria-label="FIXER 작업 흐름 · 지휘 체계 (폰)" preserveAspectRatio="xMidYMin meet">' + _defs("-m"))
    return head + "".join(svg.body) + "</svg>"


def sub_values(state: dict) -> dict[str, str]:
    by = {a["key"]: a for a in state["agents"]}
    out: dict[str, str] = {}
    run = sum(1 for t in state["running"] if t["agent"] == "lara")
    if run:
        out["lara-run"] = str(run)
    if state.get("muse_usage_percent") is not None:
        out["miu-use"] = f"{state['muse_usage_percent']:.0f}%"
    for sid, key in (("lara-use", "lara"), ("lucy-use", "lucy")):
        p = by.get(key, {}).get("usage", {}).get("percent")
        if p is not None:
            out[sid] = f"{p:.0f}%"
    if state["open_questions"]:
        out["inbox-q"] = str(state["open_questions"])
    if state["escalated"]:
        out["confirm-n"] = str(state["escalated"])
    if state.get("hermes_questions"):
        out["hermes-q"] = str(state["hermes_questions"])
    return out


def render(state: dict) -> Markup:
    glow, subs = set(state["glow"]), sub_values(state)
    return Markup(_layout(state, glow, subs) + _layout_phone(state, glow, subs))
