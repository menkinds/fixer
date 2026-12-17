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


def test_every_app_data_file_is_in_package_data():
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text())
    patterns = cfg["tool"]["setuptools"]["package-data"]["app"]
    pkg = ROOT / "app"
    matched = {p for pat in patterns for p in pkg.glob(pat) if p.is_file()}
    files = {p for p in pkg.rglob("*") if p.is_file() and p.suffix != ".py"
             and "__pycache__" not in p.parts and p.suffix != ".pyc"}
    assert {"ops_rules_default.md", "schema.sql", "spec_template.md"} <= {p.name for p in files}
    missing = sorted(str(p.relative_to(pkg)) for p in files - matched)
    assert not missing, f"not in package-data: {missing}"


from tests.test_mcp_dispatch import env, hook  # noqa: F401,E402


def test_missing_default_rules_file_does_not_break(env, tmp_path, monkeypatch):  # noqa: F811
    from app import mcp
    monkeypatch.setattr(mcp, "OPS_RULES_DEFAULT", tmp_path / "nope.md")
    r = mcp.ops_rules()
    assert set(r) == {"text", "updated_at", "updated_by"} and r["text"] == ""
