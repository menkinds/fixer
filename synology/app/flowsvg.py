"""SVG of the FIXER work flow (glass panels, curved connectors, moving dots). Two layouts: wide and narrow."""

from html import escape

from markupsafe import Markup

from .icons import ICONS

# key: (label, icon, kind). kind: sq (plain square), bot (white bot), dispatch (green signpost).
NODES = {
    "you": ("너 (YongJin)", "wrench", "sq"), "fixer": ("FIXER", "wrench", "sq"),
    "tachi": ("타치코마", "signpost", "dispatch"), "hook": ("claude-hook", "plug", "sq"),
    "lara": ("라라", "bot", "bot"), "pr": ("GitHub PR", "git-pull-request", "sq"),
    "lucy": ("루시", "bot", "bot"), "deploy": ("nas-runner", "rocket", "sq"),
    "inbox": ("질문함", "circle-help", "sq"), "webhook": ("루시 웹훅", "send", "sq"),
    "confirm": ("[확인]", "circle-check", "sq"), "motoko": ("모토코", "bot", "bot"),
}
NODES["you"] = ("너 (YongJin)", "user", "sq")

# Sub-nodes: (id, node, dx). Shown only when the state has data for them.
SUBS = [("lara-run", "lara", -26), ("lara-use", "lara", 26), ("lucy-use", "lucy", 0),
        ("inbox-q", "inbox", 0), ("confirm-n", "confirm", 0)]

WIDE = {
    "box": "-50 0 1010 610", "cls": "wide",
    "panels": [(20, 30, 220, 150, "업스트림"), (20, 220, 220, 160, "디스패처"), (330, 30, 290, 150, "라라 · 실행"),
               (330, 220, 290, 150, "질문함"), (330, 420, 290, 150, "모토코 · 회사"),
               (710, 30, 230, 150, "루시 · 검토"), (710, 420, 230, 150, "확인")],
    "nodes": {"you": (70, 90), "fixer": (190, 90), "tachi": (100, 290), "hook": (380, 90), "lara": (475, 90),
              "pr": (570, 90), "inbox": (380, 280), "webhook": (475, 280), "motoko": (380, 480),
              "lucy": (760, 90), "deploy": (880, 90), "confirm": (760, 480)},
    "ports": [(240, 270), (240, 290), (240, 310)],
    "edges": [("you", "fixer", "M98,90 L162,90"), ("fixer", "tachi", "M190,118 C190,190 100,170 100,258"),
              ("tachi", "hook", "M240,270 C300,270 300,90 352,90"),
              ("tachi", "motoko", "M240,310 C300,310 300,480 352,480"),
              ("hook", "lara", "M408,90 L447,90"), ("lara", "pr", "M503,90 L542,90"),
              ("pr", "lucy", "M598,90 L732,90"), ("lara", "inbox", "M475,118 C475,190 380,190 380,252"),
              ("inbox", "webhook", "M408,280 L447,280"),
              ("webhook", "lucy", "M503,280 C640,280 700,190 745,118"), ("lucy", "deploy", "M788,90 L852,90"),
              ("lucy", "confirm", "M775,118 C790,250 790,330 775,452"),
              ("confirm", "you", "M732,480 C640,590 -45,590 -45,300 S -30,90 42,90")],
}
NARROW = {
    "box": "-20 0 420 1110", "cls": "narrow",
    "panels": [(20, 20, 320, 150, "업스트림"), (20, 190, 320, 150, "디스패처"), (20, 360, 320, 150, "라라 · 실행"),
               (20, 530, 320, 150, "질문함"), (20, 700, 320, 150, "루시 · 검토"), (20, 870, 320, 100, "확인"),
               (20, 990, 320, 100, "모토코 · 회사")],
    "nodes": {"you": (100, 80), "fixer": (260, 80), "tachi": (180, 260), "hook": (80, 420), "lara": (180, 420),
              "pr": (280, 420), "inbox": (100, 590), "webhook": (260, 590), "lucy": (100, 760),
              "deploy": (260, 760), "confirm": (180, 920), "motoko": (180, 1040)},
    "ports": [(340, 245), (340, 260), (340, 275)],
    "edges": [("you", "fixer", "M128,80 L232,80"), ("fixer", "tachi", "M260,108 C260,170 180,150 180,228"),
              ("tachi", "hook", "M340,245 C375,290 80,320 80,392"),
              ("tachi", "motoko", "M340,275 C400,500 400,980 208,1040"),
              ("hook", "lara", "M108,420 L152,420"), ("lara", "pr", "M208,420 L252,420"),
              ("lara", "inbox", "M180,448 C180,500 100,500 100,562"), ("inbox", "webhook", "M128,590 L232,590"),
              ("webhook", "lucy", "M260,618 C260,670 100,660 100,732"),
              ("pr", "lucy", "M308,420 C395,440 395,650 115,735"), ("lucy", "deploy", "M128,760 L232,760"),
              ("lucy", "confirm", "M100,788 C100,850 180,840 180,892"),
              ("confirm", "you", "M152,920 C-15,920 -15,80 72,80")],
}


def _icon(name: str, cx: float, cy: float, size: float, color: str) -> str:
    s = size / 24
    return (f'<g transform="translate({cx - size / 2:g},{cy - size / 2:g}) scale({s:g})" fill="none" stroke="{color}" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</g>')


def _layout(lay: dict, glow: set[str], subs: dict[str, str]) -> str:
    n, uid = lay["cls"], lay["cls"]
    out = [f'<svg class="flowsvg {n}" viewBox="{lay["box"]}" xmlns="http://www.w3.org/2000/svg" role="img" '
           f'aria-label="FIXER 작업 흐름">',
           f'<defs><linearGradient id="pf-{uid}" x1="0" y1="0" x2="1" y2="1">'
           '<stop offset="0" stop-color="#2a2a6a" stop-opacity=".55"/><stop offset="1" stop-color="#4a2a80" stop-opacity=".32"/>'
           f'</linearGradient><radialGradient id="nf-{uid}" cx=".5" cy=".5" r=".7">'
           '<stop offset="0" stop-color="#ffffff" stop-opacity=".22"/><stop offset="1" stop-color="#ffffff" stop-opacity=".03"/>'
           "</radialGradient></defs>"]
    for i, (x, y, w, h, title) in enumerate(lay["panels"]):
        out.append(f'<rect class="panel" x="{x}" y="{y}" width="{w}" height="{h}" rx="26" fill="url(#pf-{uid})"/>'
                   f'<text class="ptitle" x="{x + 20}" y="{y + 26}">{escape(title)}</text>')
    for j, (a, b, d) in enumerate(lay["edges"]):
        out.append(f'<path id="e-{uid}-{j}" class="edge" d="{d}" data-from="{a}" data-to="{b}"/>')
    for j, (a, b, d) in enumerate(lay["edges"]):
        out.append(f'<g class="dots">' + "".join(
            f'<circle class="dot" r="2.6"><animateMotion dur="{3.2 + (j % 3) * .6:g}s" begin="{k * 1.6 + j * .3:g}s" '
            f'repeatCount="indefinite"><mpath href="#e-{uid}-{j}"/></animateMotion></circle>' for k in range(2)) + "</g>")
    for px, py in lay["ports"]:
        out.append(f'<circle class="port" cx="{px}" cy="{py}" r="4"/>')
    for key, (cx, cy) in lay["nodes"].items():
        label, ic, kind = NODES[key]
        size = 64 if kind == "dispatch" else 56
        on = " on" if key in glow else ""
        color = "#4ff0b0" if kind == "dispatch" else "#ffffff"
        out.append(
            f'<g class="node {kind} k-{key}{on}" data-node="{key}"><rect class="sq" x="{cx - size / 2:g}" y="{cy - size / 2:g}" '
            f'width="{size}" height="{size}" rx="16" fill="url(#nf-{uid})"/>'
            + _icon(ic, cx, cy, 30 if kind != "sq" else 26, color)
            + f'<text class="nlabel" x="{cx}" y="{cy + size / 2 + 16:g}" text-anchor="middle">{escape(label)}</text></g>')
        for sid, node, dx in SUBS:
            if node != key:
                continue
            text = subs.get(sid, "")
            sy = cy + size / 2 + 40
            out.append(
                f'<g class="sub{"" if text else " off"}" data-sub="{sid}"><line x1="{cx + dx}" y1="{cy + size / 2:g}" '
                f'x2="{cx + dx}" y2="{sy - 11:g}"/><circle cx="{cx + dx}" cy="{sy:g}" r="11"/>'
                f'<text x="{cx + dx}" y="{sy + 4:g}" text-anchor="middle">{escape(text)}</text></g>')
    out.append("</svg>")
    return "".join(out)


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
    return out


def render(state: dict) -> Markup:
    glow, subs = set(state["glow"]), sub_values(state)
    return Markup(_layout(WIDE, glow, subs) + _layout(NARROW, glow, subs))
