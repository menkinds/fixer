"""No-op scheduler stub. Step 1 never starts dispatch or wake calls."""

from .config import Settings


def start(settings: Settings) -> bool:
    """Return False always in step 1. Later jobs add real dispatch."""
    return False
