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

from . import settings_store
from .config import SECRET_KEYS
from .logging_setup import get_logger

log = get_logger("fixer.spec")

TEMPLATE = Path(__file__).with_name("spec_template.md")
SAVE_HEADING = "## Save before you finish (required, every job)"
QUESTIONS_HEADING = "## 질문"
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


_QUESTIONS_RE = re.compile(r"^[ \t]*##[ \t]*질문[ \t]*$", re.M)


def questions_section() -> str:
    """The `## 질문` section, cut from the template (heading up to the next `## ` heading or the end)."""
    text = _template()
    start = text.index("\n" + QUESTIONS_HEADING) + 1
    nxt = text.find("\n## ", start + len(QUESTIONS_HEADING))
    return text[start:nxt if nxt != -1 else len(text)].strip()


def has_questions_section(text: str) -> bool:
    return _QUESTIONS_RE.search(text) is not None


def ensure_questions_section(text: str) -> str:
    """Append the `## 질문` section once. Return the text unchanged when it already has one."""
    if has_questions_section(text):
        return text
    return text.rstrip() + "\n\n" + questions_section() + "\n"


def finalize(text: str) -> str:
    """Every outgoing spec: the Save section first, then the question section."""
    return ensure_questions_section(ensure_save_section(text))


def standard_rules() -> str:
    text = _template()
    start = text.index("## Standard rules")
    return text[start:text.index("\n## ", start + 5)].strip()


def build_follow_up(task: dict, answered: list[dict], branch: str | None) -> str:
    """Prompt for a follow-up job on the same branch and pull request. `answered` holds question/answer pairs."""
    repo, pr = task.get("repo") or "not set", task.get("pr_url") or "not recorded"
    where = (f"Branch: `{branch}`." if branch else
             "The branch name is unknown. Find the branch of the pull request above and work on that branch.")
    qa = []
    for i, q in enumerate(answered, 1):
        qa.append(f"### Question {i}\n{q['text']}\n\nAnswer:\n{q['answer']}")
    out = [
        f"# Follow-up: {task['title'].strip()} ({repo})",
        "Write this report in ASD-STE100 Simplified Technical English. Short sentences. Active voice.",
        "## Context",
        f"This is a follow-up job for the same FIXER task. Repository: `{repo}`. Pull request: {pr}. {where}",
        "An earlier job asked questions and stopped. The owner side answered them below.",
        *([f"{BODY_HEADING}\n\n{task['body'].strip()}"] if (task.get("body") or "").strip() else []),
        "## Answers\n" + ("\n\n".join(qa) or "No answers recorded."),
        "## Requirements\n"
        "1. Continue the work on the same branch and the same pull request.\n"
        "2. Do not open a second pull request. Do not start a new branch.\n"
        "3. Use the answers above. Finish the work that the questions blocked.\n"
        "4. Add tests and run them.",
        standard_rules(),
    ]
    return finalize("\n\n".join(out))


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


def chat(url: str, key: str, model: str, system: str, user: str, timeout: float = LLM_TIMEOUT) -> str:
    """One OpenAI-compatible chat call. Return the answer text. Raise on any error."""
    body: dict = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if model:
        body["model"] = model
    headers = {"Content-Type": "application/json", "User-Agent": "fixer-tachikoma/0.3"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(_llm_endpoint(url), data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - URL comes from .env
        if resp.status != 200:
            raise ValueError("status")
        data = json.loads(resp.read(1 << 20))
    content = data["choices"][0]["message"]["content"]
    if not isinstance(content, str) or not content.strip():
        raise ValueError("empty")
    return content.strip()


def llm_expand(filled: str) -> str | None:
    """Ask the optional LLM to expand the spec. Return None when it is off or fails. Never raise."""
    url = settings_store.get("FIXER_SPEC_LLM_URL").strip()
    if not url:
        return None
    try:
        return chat(url, os.environ.get("FIXER_SPEC_LLM_KEY", "").strip(),
                    settings_store.get("FIXER_SPEC_LLM_MODEL").strip(), _LLM_SYSTEM, _LLM_ASK + _scrub(filled))
    except Exception as e:  # noqa: BLE001 - any LLM error falls back to the filled template
        log.warning("spec llm failed: %s", type(e).__name__)
        return None


BODY_HEADING = "## 본문"


def with_body(text: str, task: dict) -> str:
    """Add the task body under `## 본문` when the text does not hold it yet. A prompt often points at the body
    ("목록은 본문에 있다"), and the agent sees only what is sent."""
    body = (task.get("body") or "").strip()
    if not body or body in text:
        return text
    return f"{text.rstrip()}\n\n{BODY_HEADING}\n\n{body}"


def build_spec(task: dict, base: str = DEFAULT_BASE) -> str:
    """Return the final spec for one send (not scrubbed). Reuses `sent_prompt` when it exists.
    A task prompt goes with the task body (the filled template already holds it)."""
    if task.get("sent_prompt"):
        return finalize(with_body(task["sent_prompt"], task))
    if task.get("prompt") and task["prompt"].strip():
        return finalize(with_body(task["prompt"], task))
    filled = fill_template(task, base)
    return finalize(llm_expand(filled) or filled)
