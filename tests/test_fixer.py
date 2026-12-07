import logging
import os
import re
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from app import config
from app.app import create_app
from app.logging_setup import MaskingFilter

ROOT = Path(__file__).resolve().parent.parent
SYN = ROOT / "synology"
FAKE = "fake-token-VALUE-12345"


def tracked_files() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    return [ROOT / p for p in out if p]


def test_defaults():
    s = config.load_settings({})
    assert (s.port, s.bind_host, s.data_dir) == (8830, "127.0.0.1", "/app-data")
    assert s.enabled is False and s.dispatch is False
    assert s.usage_alert_pct == 80 and s.usage_alert_ratio == 2


def test_invalid_port():
    assert config.validate({"FIXER_PORT": "abc"}) == ["FIXER_PORT"]


def test_check_hides_values():
    env = {**os.environ, "FIXER_LUCY_TOKEN": FAKE, "FIXER_HOOK_SECRET": FAKE}
    r = subprocess.run(
        [sys.executable, "-m", "app", "check"], cwd=ROOT / "synology", env=env,
        capture_output=True, text=True,
    )
    assert r.returncode == 0
    assert FAKE not in r.stdout + r.stderr
    assert "FIXER_LUCY_TOKEN OK" in r.stdout
    assert "INVALID" not in r.stdout


def test_health():
    r = TestClient(create_app()).get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_health_has_no_secrets(monkeypatch):
    monkeypatch.setenv("FIXER_LUCY_TOKEN", FAKE)
    r = TestClient(create_app()).get("/health")
    assert FAKE not in r.text
    assert "FIXER_" not in r.text


def test_log_masks_secret(monkeypatch, caplog):
    monkeypatch.setenv("FIXER_TELEGRAM_BOT_TOKEN", FAKE)
    log = logging.getLogger("fixer.test")
    log.addFilter(MaskingFilter())
    log.setLevel(logging.INFO)
    with caplog.at_level(logging.INFO, logger="fixer.test"):
        log.info("bot %s used", FAKE)
        log.info("hook_secret=abcdef")
    assert FAKE not in caplog.text
    assert "abcdef" not in caplog.text
    assert "***" in caplog.text


# Exact files exempt from the guard; each holds the words only as detection logic or test data.
EXEMPT = {
    # automerge.py detects these words in PR diffs (auto-merge rule 4)
    (SYN / "app" / "automerge.py").resolve(),
    # test_automerge.py has sample diff strings (test data for rule 4), not commands
    (ROOT / "tests" / "test_automerge.py").resolve(),
}


def test_no_forbidden_perm_commands():
    words = ["ch" + "mod", "ch" + "own"]
    me = Path(__file__).resolve()
    hits = []
    for p in tracked_files():
        if p.resolve() == me or not p.is_file():
            continue
        if p.resolve() in EXEMPT:
            continue
        try:
            text = p.read_text()
        except UnicodeDecodeError:
            continue
        hits += [f"{p.name}:{w}" for w in words if w in text]
    assert hits == []


def test_env_example_descriptions():
    lines = (SYN / ".env.example").read_text().splitlines()
    missing = []
    keys = []
    for i, line in enumerate(lines):
        m = re.match(r"([A-Z_]+)=", line)
        if not m:
            continue
        keys.append(m.group(1))
        prev = lines[i - 1] if i else ""
        if not prev.startswith("# "):
            missing.append(m.group(1))
        elif "(optional" in prev and "optional" not in prev.lower():
            missing.append(m.group(1))
    assert missing == []
    assert set(keys) == set(config.ALL_KEYS) | {"DATA_HOST_DIR", "APP_DATA_HOST_DIR"}
    optional = {"APP_DATA_HOST_DIR", "FIXER_GBRAIN_URL", "FIXER_GBRAIN_TOKEN", "FIXER_TELEGRAM_BOT_TOKEN",
                "FIXER_TELEGRAM_CHAT_ID", "FIXER_USAGE_ALERT_PCT", "FIXER_USAGE_ALERT_RATIO"}
    optional |= {k for k in keys if k.endswith("_COMPANY")}
    for i, line in enumerate(lines):
        m = re.match(r"([A-Z_]+)=", line)
        if m and m.group(1) in optional:
            assert "optional" in lines[i - 1].lower(), m.group(1)


def test_no_docker_socket():
    for p in [p for p in SYN.glob("*") if p.is_file()]:
        assert "docker.sock" not in p.read_text(), p


def compose() -> str:
    return (SYN / "docker-compose.yml").read_text()


def test_compose_host_network_and_paths():
    text = compose()
    assert re.search(r"^    network_mode: host$", text, re.M)
    assert not re.search(r"^\s*ports:", text, re.M)
    assert "build: .." not in text
    assert "${DATA_HOST_DIR:?" in text and ":/data" in text
    assert "${APP_DATA_HOST_DIR:-./app-data}:/app-data" in text
    # old Compose: short env_file form, no environment block (it would override .env)
    assert re.search(r"^    env_file:\n      - \.env$", text, re.M)
    assert "environment:" not in text
    assert "required:" not in text
    from app.config import DEFAULTS
    assert DEFAULTS["FIXER_PORT"] == "8830"
    assert DEFAULTS["FIXER_DATA_DIR"] == "/app-data"
    assert DEFAULTS["FIXER_ENABLED"] == "0" and DEFAULTS["FIXER_DISPATCH"] == "0"


def test_compose_no_named_volume():
    text = compose()
    assert not re.search(r"^volumes:", text, re.M)
    assert "fixer-data" not in text
    for line in re.findall(r"^\s+- (\S+:/\S+)$", text, re.M):
        assert line.startswith(("${", "/", "./")), line


def test_bind_host_is_localhost():
    from app.config import DEFAULTS
    assert DEFAULTS["FIXER_BIND_HOST"] == "127.0.0.1"
    assert "FIXER_BIND_HOST=127.0.0.1" in (SYN / "Dockerfile").read_text()
    for p in SYN.glob("*"):
        if p.is_file():
            assert "0.0.0.0" not in p.read_text(), p


def test_nas_files_under_synology():
    for name in ["Dockerfile", "docker-compose.yml", ".env.example", "pyproject.toml"]:
        assert (SYN / name).is_file(), name
    assert (SYN / "app" / "__init__.py").is_file()
    assert not (SYN / "fixer").exists()
    for name in ["Dockerfile", ".env.example", "fixer"]:
        assert not (ROOT / name).exists(), name
    for name in ["README_CLAUDE.md", "AI_CASE_LOG.md"]:
        assert (ROOT / name).is_file(), name


def test_no_update_feature():
    words = ["/api/update", "APP_UPDATE", "updater", "launcher"]
    me = Path(__file__).resolve()
    for p in tracked_files():
        if p.resolve() == me or not p.is_file() or p.suffix in (".md",):
            continue
        try:
            text = p.read_text().lower()
        except UnicodeDecodeError:
            continue  # binary file such as PNG
        assert not [w for w in words if w.lower() in text], p


def test_ci_jobs():
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert re.search(r"^  pytest:", text, re.M)
    assert re.search(r"^  docker-build:", text, re.M)
    assert "docker build" in text and "synology" in text and "push" not in text.split("jobs:")[1]


def test_no_secret_files_tracked():
    names = [p.name for p in tracked_files()]
    assert ".env" not in names
    assert not [n for n in names if n.startswith(".env.") and n != ".env.example"]
