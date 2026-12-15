import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_readme_session_links_exist():
    text = (ROOT / "README_CLAUDE.md").read_text(encoding="utf-8")
    names = sorted(set(re.findall(r"\[\[([^\]\n]+)\]\]", text)))
    assert names, "README_CLAUDE.md has no [[name]] links"
    missing = [n for n in names if not (ROOT / "logs" / "sessions" / f"{n}.md").is_file()]
    assert not missing, f"missing session logs in logs/sessions/: {missing}"
