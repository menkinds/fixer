"""SVG of the FIXER chain of command. One layout for phone and desktop (the SVG scales).

Top to bottom is rank: 주인 -> 대장 -> 운영 -> 에이전트 -> 저장소·배포.
Questions go 에르메스 (1차, in FIXER) -> 루시 -> 용용; a PR the merge rules hold back becomes such a question.
Agents = the fixed list below + every agent of the home cards (same data source), deduplicated by name.
"""

from html import escape

from markupsafe import Markup

from . import flow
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
SUBS = {"lara-run": ("lara", "tr"), "lara-use": ("lara", "br"), "lucy-use": ("lucy", "br"),
        "inbox-q": ("inbox", "tr"), "confirm-n": ("you", "tr"), "hermes-q": ("hermes", "tr")}
# Every fixed node opens a FIXER page. /events has no pr or deploy tag in the code, so those two open the whole list.
LINKS = {"you": "/questions?to=owner", "tasks": "/inbox", "inbox": "/questions", "docs": "/events", "hermes": "/hermes",
         "usage": "/usage", "repo": "/repos", "pr": "/events", "deploy": "/events"}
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


def _wrap(label: str, per: int = 6) -> list[str]:
    """Split an agent name into at most 2 lines. Hangul counts 1, other letters .6. Only a very long name gets an ellipsis."""
    def w(t: str) -> float:
        return sum(1 if ord(c) > 0x2E80 else .6 for c in t)
    if w(label) <= per:
        return [label]
    words = label.split()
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
                 err: set[str] = frozenset()):
        self.glow, self.subs, self.active, self.wait, self.err = glow, subs, active, wait, err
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
        mark = ' marker-end="url(#ah)"' if arrow else ""
        act = " active" if eid in self.active else ""
        self.body.append(f'<g id="{eid}" class="eg{act}" data-edge="{eid}" style="--ec:var(--{color})">'
                         f'<path class="edge {cls}"{mark} d="{d}"/><path class="pulse" pathLength="100" d="{d}"/></g>')

    def node(self, key: str, cx: float, cy: float, size: float, icon: str, label: str, tier: int, *,
             tip: str = "", kind: str = "", side: str = "", role: str = "", accent: str = "",
             agent: str = "", href: str = "", wrap: bool = False, contact: dict | None = None) -> None:
        on = " on" if key in self.glow else ""
        on += " hot" if key in self.hot else ""
        on += " err" if key in self.err else (" wait" if key in self.wait else "")
        acc = f" {accent}" if accent else ""
        tip = tip or label
        if contact is not None:  # agent node: freshness variable, dashed ring when there is no record, tooltip line
            tip = f"{label}\n{tip}\n{contact['last_contact_text']}"
            acc += " nofresh" if contact["contact_none"] else ""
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
        hit = max(size, 56)
        out.append(f'<rect class="hit" x="{cx - hit / 2:g}" y="{cy - hit / 2:g}" width="{hit:g}" height="{hit + 30:g}" fill="transparent"/>')
        if kind == "agent":  # agent icons are circles
            out.append(f'<circle class="sq" cx="{cx:g}" cy="{cy:g}" r="{size / 2:g}" fill="url(#nf)"/>')
        else:
            out.append(f'<rect class="sq" x="{cx - size / 2:g}" y="{cy - size / 2:g}" width="{size}" height="{size}" rx="{size // 3.2:g}" fill="url(#nf)"/>')
        ic = _icon(icon, cx, cy, size * .5)
        out.append(ic.replace("<g ", '<g class="aic" ', 1) if contact is not None else ic)
        if side:  # text to the right of the node (top tiers: keeps the vertical line clear)
            out.append(f'<text class="nlabel big" x="{cx + size / 2 + 14:g}" y="{cy - (2 if role else -5):g}">{escape(label)}</text>')
            if role:
                out.append(f'<text class="nsub" x="{cx + size / 2 + 14:g}" y="{cy + 16:g}">{escape(role)}</text>')
        else:
            ly = cy + size / 2 + 15
            lines = _wrap(label) if wrap else [label]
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
            out.append(f'<g class="sub{"" if text else " off"}" data-sub="{sid}"><circle cx="{bx:g}" cy="{by:g}" r="11"/>'
                       f'<text x="{bx:g}" y="{by + 3.5:g}" text-anchor="middle">{escape(text)}</text></g>')
        out.append("</g></g></a>" if href and not agent else "</g></g>")
        self.body.append("".join(out))

    def tier_label(self, tier: int, y: float) -> None:
        self.body.append(f'<text class="tier t{tier}" x="8" y="{y:g}">{escape(TIER_ORDER[tier])}</text>'
                         f'<line class="tline t{tier}" x1="8" y1="{y + 7:g}" x2="{GUT - 14}" y2="{y + 7:g}"/>')

    def panel(self, x: float, y: float, w: float, h: float, title: str, icon: str, cls: str, href: str = "") -> None:
        head = (_icon(icon, x + 22, y + 21, 15, "currentColor").replace("<g ", f'<g class="pic {cls}" ', 1)
                + f'<text class="ptitle {cls}" x="{x + 38:g}" y="{y + 26:g}">{escape(title)}</text>')
        if href:  # the title opens the header tab of the same name
            head = f'<a href="{escape(href)}" aria-label="{escape(title)} 보기">{head}</a>'
        self.body.append(f'<rect class="panel {cls}" x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="18" fill="url(#pf)"/>' + head)


NO_CONTACT = {"freshness": flow.FRESH_NONE, "contact_none": True, "last_contact_text": "마지막 접속 기록 없음"}


def _group(svg: _Svg, x: float, y: float, w: float, rows: int, title: str, cls: str, items: list[tuple], href: str = "",
           contacts: dict | None = None) -> None:
    h = 40 + rows * ROW_H
    svg.panel(x, y, w, h, title, "user" if cls == "personal" else "building-2", cls, href)
    x0 = x + (w - COLS_PER_ROW * PITCH) / 2 + PITCH / 2
    for i, (ident, label, role) in enumerate(items):
        r, c = divmod(i, COLS_PER_ROW)
        svg.node(ident, x0 + c * PITCH, y + 40 + r * ROW_H + 28, 52, "bot", label, 3, tip=role or label,
                 kind="agent", accent=cls, agent=ident, wrap=True,
                 contact=(contacts or {}).get(ident, NO_CONTACT))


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
    svg.node("lucy", CX, c1, 64, "bot", "루시", 1, tip="대장 · 질문 2차 답변, 작업 지시 · 카드 보기", side="r", role="대장 · 질문 2차", kind="lead", agent="lucy")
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
             agent="tachikoma", role="디스패처")
    svg.node("hermes", 770, ny, 56, NAV_ICONS["hermes"], "에르메스", 2, tip="질문 1차 답변(무료 LLM). 못 풀면 루시에게 · 열기",
             kind="ops", href=LINKS["hermes"], role="1차 응답")
    # a PR the merge rules hold back: Hermes asks Lucy (drawn above the FIXER panel, into the Lucy line)
    svg.edge("edge-review", f"M770,{ny - 32} V{fy - 14} H{CX + 6}", "neon-yellow", arrow=True)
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
    # tier 4: GitHub -> PR -> 배포 pipeline
    svg.tier(4)
    ry = py + ph + 70
    svg.tier_label(4, ry - 12)
    gx, prx, dpx = CX - 170, CX, CX + 170
    svg.edge("edge-agents-repo", f"M{pcx:g},{py + ph} V{ry - 36} H{gx:g} V{ry - 30}", "lane-personal", arrow=True, cls="personal")
    svg.edge("edge-agents-repo-company", f"M{ccx:g},{py + ph} V{ry - 36} H{gx:g}", "lane-company", cls="company")
    svg.node("repo", gx, ry, 56, NAV_ICONS["repo"], "GitHub", 4, tip="GitHub 레포 · 저장소 설정 열기", kind="repo", href=LINKS["repo"])
    svg.node("pr", prx, ry, 56, "git-pull-request", "PR", 4, tip="GitHub PR · CI 통과·충돌 없으면 FIXER가 병합 · 일지 열기", kind="repo", href=LINKS["pr"])
    svg.node("deploy", dpx, ry, 56, "rocket", "배포", 4, tip="nas-runner · 병합 뒤 NAS 배포 · 일지 열기", kind="repo", href=LINKS["deploy"])
    svg.edge("edge-repo-pr", f"M{gx + 34:g},{ry} H{prx - 34:g}", "neon-cyan", arrow=True)
    svg.edge("edge-pr-deploy", f"M{prx + 34:g},{ry} H{dpx - 34:g}", "neon-cyan", arrow=True)
    # progress bar under the deploy node: slides only while a deploy runs
    svg.body.append(f'<g class="dbar{" on" if "edge-pr-deploy" in active else ""}"><rect class="dtrack" x="{dpx - 24:g}" y="{ry + 32:g}" width="48" height="3" rx="1.5"/>'
                    f'<rect class="dfill" x="{dpx - 24:g}" y="{ry + 32:g}" width="16" height="3" rx="1.5"/></g>')
    svg.finish()
    height = ry + 56
    head = (f'<svg class="flowsvg" viewBox="0 0 {W} {height:g}" xmlns="http://www.w3.org/2000/svg" role="group" '
            'aria-label="FIXER 작업 흐름 · 지휘 체계" preserveAspectRatio="xMidYMid meet">'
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
