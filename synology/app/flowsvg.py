"""SVG of the FIXER chain of command. One layout for phone and desktop (the SVG scales).

Top to bottom is rank: 주인 -> 대장 -> 운영 -> 에이전트 -> 저장소·배포.
Questions go 에르메스 (1차, in FIXER) -> 루시 -> 용용; a PR the merge rules hold back becomes such a question.
Agents = the fixed list below + every agent of the home cards (same data source), deduplicated by name.
"""

from html import escape

from markupsafe import Markup

from . import flow
from .icons import ICONS

W = 420
LX, RX, CX = 54, 374, 214  # content panel edges and centre
COLS = (94, 174, 254, 334)
SPINE_L, SPINE_R, RET_X = 44, 388, 404

TIER_LABELS = ("주인", "대장", "운영", "에이전트", "저장소·배포")

# (ident, label, role). ident is the data-node used for the glow.
FIXED_PERSONAL = (
    ("lara", "라라", "코딩 · claude-hook"), ("codex", "Codex", "코딩 · codex-runner"),
    ("talia", "탈리아", "집 PC · 메일 · 일정"), ("kiwi", "키위", "코딩 · GitHub"), ("rebecca", "레베카", "Grok Bot"),
)
FIXED_COMPANY = (
    ("motoko", "모토코", "회사 코딩"), ("kusanagi", "쿠사나기", "회사 봇"), ("bato", "바토", "회사 봇 · GBrain 노트 전달"),
)
ALIAS = {**flow.ALIASES, "탈리아": "talia", "키위": "kiwi", "레베카": "rebecca", "쿠사나기": "kusanagi",
         "바토": "bato", "코덱스": "codex"}
LEADERSHIP = {"lucy", "tachikoma"}  # shown in their own tiers, not as agents

# Count badges: sub id -> (node, corner). Same ids as before, so the poll script keeps working.
TAB_LINKS = {"inbox": "/questions", "docs": "/events"}  # header tabs behind the FIXER icons
SUBS = {"lara-run": ("lara", "tr"), "lara-use": ("lara", "br"), "lucy-use": ("lucy", "br"),
        "inbox-q": ("inbox", "tr"), "confirm-n": ("you", "tr"), "hermes-q": ("hermes", "tr")}


def _ident(name: str) -> str:
    n = " ".join(name.split())
    return ALIAS.get(n) or ALIAS.get(n.casefold()) or n.casefold()


def agent_groups(state: dict) -> tuple[list[tuple], list[tuple]]:
    """(personal, company) lists of (ident, label, role). Fixed first, then the card agents, no duplicates."""
    seen: set[str] = set(LEADERSHIP)
    personal, company = [], []
    for grp, items in ((personal, FIXED_PERSONAL), (company, FIXED_COMPANY)):
        for ident, label, role in items:
            seen.add(ident)
            grp.append((ident, label, role))
    for a in state.get("agents", []):
        ident = _ident(a["name"])
        if ident in seen:
            continue
        seen.add(ident)
        personal.append((ident, a["name"], a.get("profile_summary") or ""))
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


def _clip(s: str, n: int = 8) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


class _Svg:
    def __init__(self, glow: set[str], subs: dict[str, str]):
        self.glow, self.subs = glow, subs
        self.body: list[str] = []
        self.edges = 0

    def edge(self, d: str, arrow: bool = False, dot: bool = True, cls: str = "") -> None:
        i, self.edges = self.edges, self.edges + 1
        mark = ' marker-end="url(#ah)"' if arrow else ""
        self.body.append(f'<path id="e{i}" class="edge {cls}"{mark} d="{d}"/>')
        if dot:
            self.body.append(f'<circle class="dot" r="2.4"><animateMotion dur="{3.4 + (i % 3) * .6:g}s" '
                             f'begin="{i * .4:g}s" repeatCount="indefinite"><mpath href="#e{i}"/></animateMotion></circle>')

    def node(self, key: str, cx: float, cy: float, size: float, icon: str, label: str, tier: int, *,
             title: str = "", kind: str = "", side: str = "", sub: str = "", accent: str = "",
             agent: str = "", href: str = "") -> None:
        on = " on" if key in self.glow else ""
        acc = f" {accent}" if accent else ""
        if agent:  # clickable: opens the agent card (tap target at least 48 units wide)
            out = [f'<g class="node t{tier} {kind}{acc}{on} clickable" data-node="{escape(key)}" data-agent="{escape(agent)}" '
                   f'tabindex="0" role="button" aria-expanded="false" aria-label="{escape(label)} 카드 보기">']
            hit = max(size, 48)
            out.append(f'<rect class="hit" x="{cx - hit / 2:g}" y="{cy - hit / 2:g}" width="{hit}" height="{hit + 16}" fill="transparent"/>')
        elif href:  # a link to a FIXER page (not an agent card)
            out = [f'<a href="{escape(href)}" aria-label="{escape(label)} 보기"><g class="node t{tier} {kind}{acc}{on}" data-node="{escape(key)}">']
        else:
            out = [f'<g class="node t{tier} {kind}{acc}{on}" data-node="{escape(key)}">']
        if title:
            out.append(f"<title>{escape(title)}</title>")
        if kind == "agent":  # agent icons are circles
            out.append(f'<circle class="sq" cx="{cx:g}" cy="{cy:g}" r="{size / 2:g}" fill="url(#nf)"/>')
        else:
            out.append(f'<rect class="sq" x="{cx - size / 2:g}" y="{cy - size / 2:g}" width="{size}" height="{size}" rx="{size // 3.2:g}" fill="url(#nf)"/>')
        out.append(_icon(icon, cx, cy, size * .5))
        if side:  # text to the left of the node (top tiers: keeps the vertical line clear)
            out.append(f'<text class="nlabel big" x="{cx - size / 2 - 12:g}" y="{cy - (2 if sub else -5):g}" text-anchor="end">{escape(label)}</text>')
            if sub:
                out.append(f'<text class="nsub" x="{cx - size / 2 - 12:g}" y="{cy + 14:g}" text-anchor="end">{escape(sub)}</text>')
        else:
            out.append(f'<text class="nlabel" x="{cx:g}" y="{cy + size / 2 + 14:g}" text-anchor="middle">{escape(_clip(label))}</text>')
        for sid, (n, corner) in SUBS.items():
            if n != key:
                continue
            bx = cx + size / 2 - 2
            by = cy - size / 2 + 2 if corner == "tr" else cy + size / 2 - 2
            text = self.subs.get(sid, "")
            out.append(f'<g class="sub{"" if text else " off"}" data-sub="{sid}"><circle cx="{bx:g}" cy="{by:g}" r="10"/>'
                       f'<text x="{bx:g}" y="{by + 3.5:g}" text-anchor="middle">{escape(text)}</text></g>')
        out.append("</g></a>" if href and not agent else "</g>")
        self.body.append("".join(out))

    def tier_label(self, tier: int, y0: float, y1: float) -> None:
        cy = (y0 + y1) / 2
        self.body.append(f'<line class="tline t{tier}" x1="30" y1="{y0 + 4:g}" x2="30" y2="{y1 - 4:g}"/>'
                         f'<text class="tier t{tier}" transform="translate(18,{cy:g}) rotate(-90)" text-anchor="middle">'
                         f'{escape(TIER_LABELS[tier])}</text>')

    def panel(self, y: float, h: float, title: str, icon: str, cls: str, href: str = "") -> None:
        head = (_icon(icon, LX + 20, y + 19, 14, "currentColor").replace("<g ", f'<g class="pic {cls}" ', 1)
                + f'<text class="ptitle {cls}" x="{LX + 34}" y="{y + 23:g}">{escape(title)}</text>')
        if href:  # the title opens the header tab of the same name
            head = f'<a href="{escape(href)}" aria-label="{escape(title)} 보기">{head}</a>'
        self.body.append(f'<rect class="panel {cls}" x="{LX}" y="{y:g}" width="{RX - LX}" height="{h:g}" rx="22" fill="url(#pf)"/>' + head)


def _group(svg: _Svg, y: float, title: str, cls: str, items: list[tuple], href: str = "") -> tuple[float, float]:
    rows = max(1, -(-len(items) // 4))
    h = 34 + rows * 74
    svg.panel(y, h, title, "user" if cls == "personal" else "building-2", cls, href)
    for i, (ident, label, role) in enumerate(items):
        r, c = divmod(i, 4)
        svg.node(ident, COLS[c], y + 34 + r * 74 + 24, 44, "bot", label, 3, title=f"{label} · {role}" if role else label,
                 kind="agent", accent=cls, agent=ident)
    return y + h, y + h / 2


def _layout(state: dict, glow: set[str], subs: dict[str, str]) -> str:
    svg = _Svg(glow, subs)
    personal, company = agent_groups(state)

    # tier 0: 주인
    y0, c0 = 8, 52
    svg.node("you", CX, c0, 72, "user", "YongJin (너)", 0, title="주인", side="l", sub="주인", kind="owner")
    svg.node("usage", COLS[3], c0, 52, "chart-line", "추이", 2, title="추이 · 한도 사용량", kind="ops", href="/usage")
    svg.tier_label(0, y0, 96)
    # tier 1: 대장
    c1 = 148
    svg.edge(f"M{CX},{c0 + 36} V{c1 - 32}", arrow=True)
    svg.node("lucy", CX, c1, 64, "bot", "루시", 1, title="대장 · 질문 2차 답변, 작업 지시", side="l", sub="대장 · 질문 2차", kind="lead", agent="lucy")
    svg.body.append(f'<g class="crown" style="color:var(--warn)">{_icon("crown", CX + 26, c1 - 28, 16, "currentColor")}</g>')
    svg.tier_label(1, 104, 192)
    # tier 2: 운영 (FIXER with 타치코마 and the first responder 에르메스 inside)
    fy, fh = 200, 204
    svg.edge(f"M{CX},{c1 + 32} V{fy}", arrow=True)
    svg.panel(fy, fh, "FIXER", "wrench", "ops")
    ny = fy + 34 + 26
    for key, cx, ic, label, ttl in (("tasks", COLS[0], "list-checks", "작업함", "작업함"), ("inbox", COLS[1], "circle-help", "질문함", "질문함"),
                                    ("docs", COLS[2], "scroll-text", "문서함", "문서함")):
        svg.node(key, cx, ny, 52, ic, label, 2, title=ttl, kind="ops", href=TAB_LINKS.get(key, ""))
    svg.node("tachi", COLS[3], ny, 56, "signpost", "타치코마", 2, title="타치코마 · FIXER 안의 스케줄러(디스패처)", kind="dispatch", agent="tachikoma")
    hy = ny + 92
    svg.node("hermes", COLS[3], hy, 52, "bot-message-square", "에르메스", 2,
             title="에르메스 · 질문 1차 답변(무료 LLM). 못 풀면 루시에게", kind="ops", href="/hermes")
    chips = (("질문 → 에르메스", "1차 · 무료 LLM", "질문 -> 에르메스"),
             ("에르메스 → 루시", "못 풀면 넘김", "에르메스 -> 루시"),
             ("루시 → 용용", "용용이 답할 질문", "루시 -> 용용 (2시간 무응답도)"))
    for j, (a, b, tip) in enumerate(chips):
        yy = fy + 116 + j * 24
        svg.body.append(f'<g class="chip"><title>{escape(tip)}</title><rect x="{LX + 14}" y="{yy:g}" width="100" height="16" rx="8"/>'
                        f'<text x="{LX + 64}" y="{yy + 11.5:g}" text-anchor="middle">{a}</text>'
                        f'<text class="cdesc" x="{LX + 122}" y="{yy + 11.5:g}">{b}</text></g>')
    svg.tier_label(2, fy, fy + fh)
    # tier 3: 에이전트
    py = fy + fh + 22
    pb, pm = _group(svg, py, "개인", "personal", personal, "/inbox?l=personal")
    cy_ = pb + 14
    cb, cm = _group(svg, cy_, "회사", "company", company, "/inbox?l=company")
    svg.edge(f"M{COLS[3] + 28},{ny} H{SPINE_R} V{cm} H{RX}")  # 타치코마 sends work to the agents
    svg.edge(f"M{SPINE_R},{pm} H{RX}", dot=False)
    svg.tier_label(3, py, cb)
    # tier 4: 저장소·배포
    ry = cb + 24 + 24
    svg.edge(f"M{LX},{pm} H{SPINE_L} V{ry} H{COLS[0] - 24}", arrow=True, cls="personal")
    svg.edge(f"M{LX},{cm} H{SPINE_L} V{ry}", dot=False, cls="company")
    svg.node("repo", COLS[0], ry, 48, "github", "GitHub 레포", 4, title="GitHub 레포 · 저장소 설정", kind="repo", href="/repos")
    svg.node("pr", CX, ry, 48, "git-pull-request", "GitHub PR", 4,
             title="GitHub PR · CI 통과·충돌 없으면 FIXER가 병합", kind="repo")
    svg.node("deploy", COLS[3], ry, 48, "rocket", "nas-runner", 4, title="nas-runner · 병합 뒤 NAS 배포", kind="repo")
    svg.edge(f"M{COLS[0] + 24},{ry} H{CX - 24}", arrow=True)
    jx = (CX + COLS[3]) / 2
    svg.edge(f"M{CX + 24},{ry} H{COLS[3] - 24}", arrow=True)
    yb = ry + 50
    # a PR the merge rules hold back becomes a question: back up to the first responder
    svg.edge(f"M{jx:g},{ry} V{yb} H{RET_X} V{hy} H{COLS[3] + 26 + 2}", arrow=True, cls="review")
    svg.body.append(f'<circle class="junction" cx="{jx:g}" cy="{ry}" r="3"/>'
                    f'<text class="rlabel" x="{RET_X - 6}" y="{yb + 13}" text-anchor="end">멈추면 질문</text>')
    svg.tier_label(4, ry - 30, yb + 4)
    height = yb + 22
    head = (f'<svg class="flowsvg" viewBox="0 0 {W} {height:g}" xmlns="http://www.w3.org/2000/svg" role="img" '
            'aria-label="FIXER 작업 흐름 · 지휘 체계">'
            '<defs><linearGradient id="pf" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="var(--surface-2)" stop-opacity=".9"/>'
            '<stop offset="1" stop-color="var(--surface)" stop-opacity=".9"/></linearGradient>'
            '<radialGradient id="nf" cx=".5" cy=".5" r=".7"><stop offset="0" stop-color="var(--neon-cyan)" stop-opacity=".18"/>'
            '<stop offset="1" stop-color="var(--neon-cyan)" stop-opacity=".03"/></radialGradient>'
            '<marker id="ah" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">'
            '<path d="M0,0 L8,4 L0,8 z" fill="var(--muted)"/></marker></defs>')
    return head + "".join(svg.body) + "</svg>"


def sub_values(state: dict) -> dict[str, str]:
    by = {a["key"]: a for a in state["agents"]}
    out: dict[str, str] = {}
    run = sum(1 for t in state["running"] if t["agent"] == "lara")
    if run:
        out["lara-run"] = str(run)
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
    return Markup(_layout(state, set(state["glow"]), sub_values(state)))
