"""Config loader. Reads environment variables only."""

import os
from dataclasses import dataclass
from typing import Mapping

DEFAULTS: dict[str, str] = {
    "FIXER_PORT": "8830",
    "FIXER_BIND_HOST": "127.0.0.1",
    "FIXER_DATA_DIR": "/app-data",
    "FIXER_ENABLED": "0",
    "FIXER_DISPATCH": "0",
    "FIXER_USAGE_ALERT_PCT": "80",
    "FIXER_USAGE_ALERT_RATIO": "2",
}

SECRET_KEYS: tuple[str, ...] = (
    "FIXER_LUCY_TOKEN",
    "FIXER_LARA_TOKEN",
    "FIXER_MOTOKO_TOKEN",
    "FIXER_WAKE_KEY",
    "FIXER_WAKE_KEY_COMPANY",
    "FIXER_HOOK_SECRET",
    "FIXER_HOOK_SECRET_COMPANY",
    "FIXER_GBRAIN_TOKEN",
    "FIXER_TELEGRAM_BOT_TOKEN",
    "FIXER_OAUTH_ALLOWED_EMAILS",
)

PLAIN_KEYS: tuple[str, ...] = (
    "FIXER_WAKE_URL",
    "FIXER_WAKE_URL_COMPANY",
    "FIXER_HOOK_URL",
    "FIXER_HOOK_URL_COMPANY",
    "FIXER_GBRAIN_URL",
    "FIXER_TELEGRAM_CHAT_ID",
    "FIXER_PUBLIC_BASE_URL",
    "FIXER_OAUTH_REDIRECT_HOSTS",
    "FIXER_REPOS",
)

ALL_KEYS: tuple[str, ...] = tuple(DEFAULTS) + PLAIN_KEYS + SECRET_KEYS

INT_KEYS = ("FIXER_PORT",)
FLAG_KEYS = ("FIXER_ENABLED", "FIXER_DISPATCH")
NUM_KEYS = ("FIXER_USAGE_ALERT_PCT", "FIXER_USAGE_ALERT_RATIO")


@dataclass(frozen=True)
class Settings:
    port: int
    bind_host: str
    data_dir: str
    enabled: bool
    dispatch: bool
    usage_alert_pct: float
    usage_alert_ratio: float
    values: dict[str, str]  # raw values; never print this


def _get(env: Mapping[str, str], key: str) -> str:
    val = env.get(key)
    if val is None or val == "":
        return DEFAULTS.get(key, "")
    return val


def validate(env: Mapping[str, str] | None = None) -> list[str]:
    """Return the names of settings that have an invalid value."""
    env = os.environ if env is None else env
    bad: list[str] = []
    for key in INT_KEYS:
        try:
            if not 1 <= int(_get(env, key)) <= 65535:
                bad.append(key)
        except ValueError:
            bad.append(key)
    for key in FLAG_KEYS:
        if _get(env, key) not in ("0", "1"):
            bad.append(key)
    for key in NUM_KEYS:
        try:
            float(_get(env, key))
        except ValueError:
            bad.append(key)
    return bad


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    bad = validate(env)
    if bad:
        raise ValueError("invalid settings: " + ", ".join(bad))
    values = {k: _get(env, k) for k in ALL_KEYS}
    return Settings(
        port=int(values["FIXER_PORT"]),
        bind_host=values["FIXER_BIND_HOST"],
        data_dir=values["FIXER_DATA_DIR"],
        enabled=values["FIXER_ENABLED"] == "1",
        dispatch=values["FIXER_DISPATCH"] == "1",
        usage_alert_pct=float(values["FIXER_USAGE_ALERT_PCT"]),
        usage_alert_ratio=float(values["FIXER_USAGE_ALERT_RATIO"]),
        values=values,
    )
