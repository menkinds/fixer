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
    "FIXER_SCHEDULER_INTERVAL": "300",
    "FIXER_LIMIT_FALLBACK_SECONDS": "18000",
    "FIXER_RETRY_BACKOFF_SECONDS": "60,300,900",
    "FIXER_MAX_CONCURRENT": "1",
    "FIXER_HOOK_TIMEOUT_MIN": "45",
    "FIXER_CI_TIMEOUT_MIN": "20",
    "FIXER_QUESTION_ROUTE": "lucy",
    "FIXER_HERMES_TIMEOUT_MIN": "10",
    "FIXER_LUCY_TIMEOUT_MIN": "120",
    "FIXER_LUCY_RESEND_MIN": "30",
    "FIXER_CHAT_WAKE_HOURLY_CAP": "6",
    "FIXER_CHAT_TURN_CAP": "6",
    "FIXER_NAS_RUNNER_UTC_OFFSET": "+09:00",
}

SECRET_KEYS: tuple[str, ...] = (
    "FIXER_LUCY_TOKEN",
    "FIXER_LARA_TOKEN",
    "FIXER_MOTOKO_TOKEN",
    "FIXER_HERMES_TOKEN",
    "FIXER_EYES_TOKEN",
    "FIXER_HERMES_WEBHOOK_SECRET",
    "FIXER_HOOK_SECRET",
    "FIXER_GBRAIN_AGENTS_TOKEN",
    "FIXER_LUCY_WEBHOOK_SECRET",
    "FIXER_TELEGRAM_BOT_TOKEN",
    "FIXER_TELEGRAM_CHAT_ID",
    "FIXER_OAUTH_ALLOWED_EMAILS",
    "FIXER_SPEC_LLM_KEY",
    "FIXER_QA_LLM_KEY",
    "FIXER_ATTACHMENT_SIGN_SECRET",
    "FIXER_GITHUB_TOKEN",
    "FIXER_NAS_RUNNER_TOKEN",
    "FIXER_HERMES_API_KEY",
    "FIXER_PENDING_KEYS",
    "FIXER_MUSE_WEBHOOK_SECRET",
)

PLAIN_KEYS: tuple[str, ...] = (
    "FIXER_HOOK_URL",
    "FIXER_GBRAIN_URL",
    "FIXER_LUCY_WEBHOOK_URL",
    "FIXER_HERMES_WEBHOOK_URL",
    "FIXER_PUBLIC_BASE_URL",
    "FIXER_OAUTH_REDIRECT_HOSTS",
    "FIXER_REPOS",
    "FIXER_APP_LINKS",
    "FIXER_SPEC_LLM_URL",
    "FIXER_SPEC_LLM_MODEL",
    "FIXER_QA_LLM_URL",
    "FIXER_QA_LLM_MODEL",
    "FIXER_ATTACHMENT_MAX_BYTES",
    "FIXER_ATTACHMENT_MAX_COUNT",
    "FIXER_ATTACHMENT_TTL_SECONDS",
    "FIXER_ATTACHMENT_INLINE_MAX_BYTES",
    "FIXER_NAS_RUNNER_URL",
    "FIXER_HERMES_URL",
    "FIXER_MUSE_WEBHOOK_URL",
)

OPTIONAL_KEYS: tuple[str, ...] = ("FIXER_PENDING_PUBLIC_AGENTS", "FIXER_MUSE_ANSWER_TIMEOUT_MIN", "FIXER_MIU_FIRST_EVENTS",
                                  "FIXER_CHAT_PAUSED")

ALL_KEYS: tuple[str, ...] = tuple(DEFAULTS) + PLAIN_KEYS + SECRET_KEYS + OPTIONAL_KEYS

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
    scheduler_interval: int
    limit_fallback_seconds: int
    retry_backoff: tuple[int, ...]
    max_concurrent: int
    hook_timeout_min: int
    values: dict[str, str]  # raw values; never print this


def _get(env: Mapping[str, str], key: str) -> str:
    val = env.get(key)
    if val is None or val == "":
        return DEFAULTS.get(key, "")
    return val


def _default_env() -> Mapping[str, str]:
    """Non-secret settings come from settings_store (db > env > default); the rest from os.environ."""
    from .settings_store import StoreEnv  # late import: settings_store imports config

    return StoreEnv()  # type: ignore[return-value]


def validate(env: Mapping[str, str] | None = None) -> list[str]:
    """Return the names of settings that have an invalid value."""
    env = _default_env() if env is None else env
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
    if not _in_range(_get(env, "FIXER_SCHEDULER_INTERVAL"), 30, 3600):
        bad.append("FIXER_SCHEDULER_INTERVAL")
    if not _in_range(_get(env, "FIXER_LIMIT_FALLBACK_SECONDS"), 1, 10**7):
        bad.append("FIXER_LIMIT_FALLBACK_SECONDS")
    if not _in_range(_get(env, "FIXER_MAX_CONCURRENT"), 1, 5):
        bad.append("FIXER_MAX_CONCURRENT")
    if not _in_range(_get(env, "FIXER_HOOK_TIMEOUT_MIN"), 10, 120):
        bad.append("FIXER_HOOK_TIMEOUT_MIN")
    if not _in_range(_get(env, "FIXER_CI_TIMEOUT_MIN"), 1, 240):
        bad.append("FIXER_CI_TIMEOUT_MIN")
    if _get(env, "FIXER_QUESTION_ROUTE") not in ("lucy", "hermes", "llm"):
        bad.append("FIXER_QUESTION_ROUTE")
    if not _in_range(_get(env, "FIXER_HERMES_TIMEOUT_MIN"), 1, 120):
        bad.append("FIXER_HERMES_TIMEOUT_MIN")
    if not _in_range(_get(env, "FIXER_LUCY_TIMEOUT_MIN"), 0, 10080):
        bad.append("FIXER_LUCY_TIMEOUT_MIN")
    if not _in_range(_get(env, "FIXER_LUCY_RESEND_MIN"), 0, 10080):
        bad.append("FIXER_LUCY_RESEND_MIN")
    if _backoff(_get(env, "FIXER_RETRY_BACKOFF_SECONDS")) is None:
        bad.append("FIXER_RETRY_BACKOFF_SECONDS")
    return bad


def _in_range(text: str, low: int, high: int) -> bool:
    try:
        return low <= int(text) <= high
    except ValueError:
        return False


def _backoff(text: str) -> tuple[int, ...] | None:
    """Parse a comma list of seconds. Return None when it is not valid."""
    try:
        nums = tuple(int(p.strip()) for p in text.split(",") if p.strip())
    except ValueError:
        return None
    return nums if nums and all(n >= 0 for n in nums) else None


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = _default_env() if env is None else env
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
        scheduler_interval=int(values["FIXER_SCHEDULER_INTERVAL"]),
        limit_fallback_seconds=int(values["FIXER_LIMIT_FALLBACK_SECONDS"]),
        retry_backoff=_backoff(values["FIXER_RETRY_BACKOFF_SECONDS"]) or (60,),
        max_concurrent=int(values["FIXER_MAX_CONCURRENT"]),
        hook_timeout_min=int(values["FIXER_HOOK_TIMEOUT_MIN"]),
        values=values,
    )
