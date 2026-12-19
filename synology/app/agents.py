"""One table of agents: who they are, which env key holds their token, which lanes and which MCP tools they get.

AGENTS is the one role table. Change what a role may call by editing its tools tuple. tools=None means every tool.
A new agent connects with OAuth (the owner picks name, role and lanes on the consent screen), so no row and no
.env value is needed for it. token_env is only for the older fixed Bearer tokens (legacy: lucy, lara, motoko,
hermes); None means the role has no fixed token. An empty token env value disables that legacy token.
Token values are never stored or logged here; only the env key names.
"""

from dataclasses import dataclass

from .db import LANES

# Chatroom (대화방) tools: personal-lane participants only (lucy, muse, kiwi, hermes). See chat.py.
CHAT_TOOLS = ("chat_list_threads", "chat_open_thread", "chat_read", "chat_post", "chat_ack",
              "chat_pin_decision", "chat_create_task")
# Read tools: no change to any data.
READ_TOOLS = ("list_tasks", "get_task", "get_task_history", "get_attachment", "list_questions")
# First version of the worker roles. Hermes keeps the rights it already had (create_task, answer_question,
# escalate_to_lucy) so the running question flow does not break.
HERMES_TOOLS = (*READ_TOOLS, "claim_event", "append_note", "report_event",
                "create_task", "answer_question", "escalate_to_muse", "escalate_to_lucy", "get_ops_rules", *CHAT_TOOLS)
# Muse gets escalate_to_lucy too (she is the level above Hermes) but not escalate_to_muse.
MUSE_TOOLS = (*(t for t in HERMES_TOOLS if t != "escalate_to_muse"), "close_task", "ask_lucy", "update_task",
              "report_usage", "escalate_event_to_lucy", "list_pending_events")  # report_usage: only for itself (mcp.py)
# Kiwi (Pickle app wiki assistant): reads and closes only questions routed to it, asks Lucy, reports answers.
KIWI_TOOLS = ("list_questions", "answer_question", "ask_lucy", "report_event", *CHAT_TOOLS)
# eyes (menkinds/eyes) files layout issues found in fixture-mode screenshots.
EYES_TOOLS = (*READ_TOOLS, "create_task", "append_note")


@dataclass(frozen=True)
class Agent:
    name: str
    token_env: str | None  # legacy fixed Bearer token env key, None = OAuth only
    lanes: tuple[str, ...]
    tools: tuple[str, ...] | None = None  # None = all tools
    mcp_only: bool = False  # token is not valid on /api/
    audit_create: bool = False  # create_task writes a 문서함 entry with this agent as actor


AGENTS: tuple[Agent, ...] = (
    Agent("lucy", "FIXER_LUCY_TOKEN", LANES),
    Agent("lara", "FIXER_LARA_TOKEN", ("personal",)),
    Agent("motoko", "FIXER_MOTOKO_TOKEN", ("company",)),
    Agent("hermes", "FIXER_HERMES_TOKEN", ("personal",), HERMES_TOOLS, mcp_only=True, audit_create=True),
    Agent("muse", None, ("personal",), MUSE_TOOLS, mcp_only=True, audit_create=True),
    Agent("kiwi", None, ("personal",), KIWI_TOOLS, mcp_only=True),
    Agent("eyes", "FIXER_EYES_TOKEN", ("personal",), EYES_TOOLS, mcp_only=True, audit_create=True),
)
BY_NAME = {a.name: a for a in AGENTS}
# Names an OAuth agent may not take: FIXER already shows them as something else.
RESERVED = ("owner", "tachikoma", "claude-runner", "runner", "fixer", "system", "claudia", "kusanagi", "codex", "valerie")
# Agents that must not choose their own display name in a request.
FIXED_NAME = tuple(a.name for a in AGENTS if a.tools is not None)


def allowed(role: str | None, tool: str) -> bool:
    """True when the agent may call the tool. role None (OAuth token) is not limited here."""
    agent = BY_NAME.get(role) if role else None
    return agent is None or agent.tools is None or tool in agent.tools


def tool_names(role: str | None, names) -> list[str]:
    return [n for n in names if allowed(role, n)]
