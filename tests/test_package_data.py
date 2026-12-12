"""Every file under app/static and app/templates must match a package-data pattern.
Docker runs `pip install .`, so a file that no pattern matches is missing in production."""
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "synology"


def test_static_and_templates_are_in_package_data():
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text())
    patterns = cfg["tool"]["setuptools"]["package-data"]["app"]
    pkg = ROOT / "app"
    matched = {p for pat in patterns for p in pkg.glob(pat) if p.is_file()}
    files = {p for d in ("static", "templates") for p in (pkg / d).rglob("*")
             if p.is_file() and "__pycache__" not in p.parts}
    missing = sorted(str(p.relative_to(pkg)) for p in files - matched)
    assert not missing, f"not in package-data: {missing}"
