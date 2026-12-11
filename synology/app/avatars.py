"""Avatar pictures of agents. ONE place: agent id (see flow.canon) -> file in static/avatars/.
An agent that is not listed here keeps the robot icon."""

AVATARS = {
    "lucy": "lucy.png", "talia": "talia.png", "kiwi": "kiwi.png", "rebecca": "rebecca.png",
    "bato": "batou.png", "motoko": "motoko.png", "tachikoma": "tachikoma.png", "v": "v.png",
}


def avatar_url(ident: str) -> str:
    """URL of the avatar of an agent id, or "" when the agent has none."""
    f = AVATARS.get((ident or "").casefold())
    return f"/static/avatars/{f}" if f else ""
