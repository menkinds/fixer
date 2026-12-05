"""Build the work spec that Tachikoma sends to Lara.

A task with a `prompt` keeps that text. A task without one gets `spec_template.md` filled from
its fields (and, when FIXER_SPEC_LLM_URL is set, expanded by an OpenAI-compatible endpoint).
Every result passes `ensure_save_section`. Edit `spec_template.md` to change the spec shape.
"""

import json
import os
import re
import urllib.request
from pathlib import Path

from .config import SECRET_KEYS
from .logging_setup import get_logger

log = get_logger("fixer.spec")

TEMPLATE = Path(__file__).with_name("spec_template.md")
SAVE_HEADING = "## Save before you finish (required, every job)"
DEFAULT_BASE = "main"
LLM_TIMEOUT = 40.0
_LLM_SYSTEM = (
    "You write job specs for a coding bot in ASD-STE100 Simplified Technical English. "
    "Use short sentences, one instruction per sentence, active voice."
)
_LLM_ASK = (
    "Expand the filled spec template below into a complete ASD-STE100 spec. Keep the same headings. "
    "Keep the '## Standard rules' and the '" + SAVE_HEADING + "' sections unchanged. "
    "Do not invent facts. Return only the spec markdown.\n\n"
)


def _template() -> str:
    return TEMPLATE.read_text(encoding="utf-8")


def save_section() -> str:
    """The standard Save section, cut from the template (heading up to the next `## ` heading)."""
    text = _template()
    start = text.index(SAVE_HEADING)
    nxt = text.find("\n## ", start + len(SAVE_HEADING))
    return text[start:nxt if nxt != -1 else len(text)].strip()


def has_save_section(text: str) -> bool:
    return SAVE_HEADING in text or ("/save" in text and "README_CLAUDE.md" in text)


def ensure_save_section(text: str) -> str:
    """Append the Save section once. Return the text unchanged when it already has one."""
    if has_save_section(text):
        return text
    return text.rstrip() + "\n\n" + save_section() + "\n"


_CHECK = re.compile(r"^\s*[-*]\s*\[[ xX]\]\s*(.+)$")
_STEP = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+(?!\[[ xX]\])(.+)$")


def fill_template(task: dict, base: str = DEFAULT_BASE) -> str:
    """Fill the template from title, body, repo, base. Invent nothing."""
    title, body, repo = task["title"].strip(), (task.get("body") or "").strip(), task.get("repo") or ""
    lines = body.splitlines()
    checks = [m.group(1).strip() for m in map(_CHECK.match, lines) if m]
    steps = [m.group(1).strip() for m in map(_STEP.match, lines) if m]
    ctx = [f"The owner asked for this work in FIXER. Repository: `{repo or 'not set'}`. Base branch: `{base}`."]
    ctx.append(body if body else "The task has no notes. Ask the owner when a detail is unclear.")
    reqs = ([f"{i}. {s}" for i, s in enumerate(steps, 1)] if steps
            else [f"1. Do this work: {title}.", "2. Read the repository files before you change them."])
    check_lines = [f"- [ ] {c}" for c in checks] or [f"- [ ] The work in the goal is done: {title}."]
    out = _template()
    for key, val in (("GOAL", title), ("REPO", repo or "no repo"), ("CONTEXT", "\n\n".join(ctx)),
                     ("REQUIREMENTS", "\n".join(reqs)), ("CHECKS", "\n".join(check_lines))):
        out = out.replace("{{" + key + "}}", val)
    return out


def _scrub(text: str) -> str:
    for key in SECRET_KEYS:
        val = os.environ.get(key, "")
        if val:
            text = text.replace(val, "***")
    return text


def _llm_endpoint(url: str) -> str:
    url = url.strip().rstrip("/")
    return url if url.endswith("/chat/completions") else url + "/v1/chat/completions"


def llm_expand(filled: str) -> str | None:
    """Ask the optional LLM to expand the spec. Return None when it is off or fails. Never raise."""
    url = os.environ.get("FIXER_SPEC_LLM_URL", "").strip()
    if not url:
        return None
    try:
        body: dict = {"messages": [{"role": "system", "content": _LLM_SYSTEM},
                                   {"role": "user", "content": _LLM_ASK + _scrub(filled)}]}
        model = os.environ.get("FIXER_SPEC_LLM_MODEL", "").strip()
        if model:
            body["model"] = model
        headers = {"Content-Type": "application/json", "User-Agent": "fixer-tachikoma/0.3"}
        key = os.environ.get("FIXER_SPEC_LLM_KEY", "").strip()
        if key:
            headers["Authorization"] = f"Bearer {key}"
        req = urllib.request.Request(_llm_endpoint(url), data=json.dumps(body).encode(), headers=headers,
                                     method="POST")
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT) as resp:  # noqa: S310 - URL comes from .env
            if resp.status != 200:
                raise ValueError("status")
            data = json.loads(resp.read(1 << 20))
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("empty")
        return content.strip()
    except Exception as e:  # noqa: BLE001 - any LLM error falls back to the filled template
        log.warning("spec llm failed: %s", type(e).__name__)
        return None


def build_spec(task: dict, base: str = DEFAULT_BASE) -> str:
    """Return the final spec for one send (not scrubbed). Reuses `sent_prompt` when it exists."""
    if task.get("sent_prompt"):
        return ensure_save_section(task["sent_prompt"])
    if task.get("prompt") and task["prompt"].strip():
        return ensure_save_section(task["prompt"])
    filled = fill_template(task, base)
    return ensure_save_section(llm_expand(filled) or filled)
