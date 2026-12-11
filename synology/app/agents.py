"""One table of agents: who they are, which env key holds their token, which lanes and which MCP tools they get.

Add an agent by adding one row to AGENTS. Change what an agent may call by editing its tools tuple.
tools=None means every tool. An empty token env value disables the agent (its token never matches).
Token values are never stored or logged here; only the env key names.
"""

from dataclasses import dataclass

from .db import LANES

# Read tools: no change to any data.
READ_TOOLS = ("list_tasks", "get_task", "get_task_history", "get_attachment", "list_questions")
# First version of the worker roles. Hermes keeps the rights it already had (create_task, answer_question,
# escalate_to_lucy) so the running question flow does not break.
HERMES_TOOLS = (*READ_TOOLS, "claim_event", "append_note", "report_event",
                "create_task", "answer_question", "escalate_to_lucy")
MUSE_TOOLS = (*(t for t in HERMES_TOOLS if t != "escalate_to_lucy"), "close_task", "ask_lucy", "update_task")


@dataclass(frozen=True)
class Agent:
    name: str
    token_env: str
    lanes: tuple[str, ...]
    tools: tuple[str, ...] | None = None  # None = all tools
    mcp_only: bool = False  # token is not valid on /api/
    audit_create: bool = False  # create_task writes a 문서함 entry with this agent as actor


AGENTS: tuple[Agent, ...] = (
    Agent("lucy", "FIXER_LUCY_TOKEN", LANES),
    Agent("lara", "FIXER_LARA_TOKEN", ("personal",)),
    Agent("motoko", "FIXER_MOTOKO_TOKEN", ("company",)),
    Agent("hermes", "FIXER_HERMES_TOKEN", ("personal",), HERMES_TOOLS, mcp_only=True, audit_create=True),
    Agent("muse", "FIXER_MUSE_TOKEN", ("personal",), MUSE_TOOLS, mcp_only=True, audit_create=True),
)
BY_NAME = {a.name: a for a in AGENTS}
# Agents that must not choose their own display name in a request.
FIXED_NAME = tuple(a.name for a in AGENTS if a.tools is not None)


def allowed(role: str | None, tool: str) -> bool:
    """True when the agent may call the tool. role None (OAuth token) is not limited here."""
    agent = BY_NAME.get(role) if role else None
    return agent is None or agent.tools is None or tool in agent.tools


def tool_names(role: str | None, names) -> list[str]:
    return [n for n in names if allowed(role, n)]
