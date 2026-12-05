"""Parse the `## 질문` section of a hook job report into a list of questions."""

import re

_HEADING = re.compile(r"^[ \t]*##[ \t]*질문[ \t]*$", re.M)
_NEXT_HEADING = re.compile(r"^[ \t]*#{1,2}[ \t]+\S", re.M)
_MARKER = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.*)$")
_NONE = {"none", "n/a", "na", "없음", "no questions", "no question"}
_TEMPLATE_LINE = "if a decision blocks the work"
MAX_QUESTION = 1000


def _is_none(text: str) -> bool:
    return text.strip().strip("`*_.:!").strip().lower() in _NONE


def _items(body: str) -> list[str]:
    lines = body.splitlines()
    if any(_MARKER.match(ln) for ln in lines):
        items: list[list[str]] = []
        for ln in lines:
            m = _MARKER.match(ln)
            if m:
                items.append([m.group(1).strip()])
            elif ln.strip() and items:
                items[-1].append(ln.strip())
            elif ln.strip():
                items.append([ln.strip()])
        return [" ".join(i) for i in items]
    return [" ".join(p.split()) for p in re.split(r"\n\s*\n", body)]


def parse_questions(text: str | None) -> list[str]:
    """Return one string per question under `## 질문`. Return [] when there is none."""
    if not isinstance(text, str):
        return []
    found: list[str] = []
    for m in _HEADING.finditer(text):
        rest = text[m.end():]
        nxt = _NEXT_HEADING.search(rest)
        body = rest[:nxt.start()] if nxt else rest
        for item in _items(body):
            item = item.strip()
            if not item or _is_none(item) or item.lower().startswith(_TEMPLATE_LINE):
                continue
            found.append(item[:MAX_QUESTION])
    return found
