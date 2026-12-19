"""Data for the /settings screen: grouped non-secret settings, save/reset, read-only secret list.

Writes go through settings_store only (one store). A secret value is never returned from here:
secrets show as "set"/"empty" plus the first 4 hex characters of sha256(value).
"""

import hashlib
import os

from . import config, settings_store

GROUPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("lists", "저장소·앱 목록", ("FIXER_REPOS", "FIXER_APP_LINKS")),
    ("limits", "한도·시간", (
        "FIXER_HOOK_TIMEOUT_MIN", "FIXER_CI_TIMEOUT_MIN", "FIXER_HERMES_TIMEOUT_MIN", "FIXER_LUCY_TIMEOUT_MIN",
        "FIXER_LUCY_RESEND_MIN", "FIXER_MUSE_ANSWER_TIMEOUT_MIN", "FIXER_RETRY_BACKOFF_SECONDS",
        "FIXER_LIMIT_FALLBACK_SECONDS", "FIXER_MAX_CONCURRENT", "FIXER_SCHEDULER_INTERVAL",
        "FIXER_USAGE_ALERT_PCT", "FIXER_USAGE_ALERT_RATIO", "FIXER_ATTACHMENT_MAX_BYTES",
        "FIXER_ATTACHMENT_MAX_COUNT", "FIXER_ATTACHMENT_TTL_SECONDS", "FIXER_ATTACHMENT_INLINE_MAX_BYTES")),
    ("routes", "주소·경로", (
        "FIXER_PUBLIC_BASE_URL", "FIXER_HOOK_URL", "FIXER_GBRAIN_URL", "FIXER_LUCY_WEBHOOK_URL",
        "FIXER_HERMES_WEBHOOK_URL", "FIXER_MUSE_WEBHOOK_URL", "FIXER_HERMES_URL", "FIXER_NAS_RUNNER_URL",
        "FIXER_SPEC_LLM_URL", "FIXER_QA_LLM_URL", "FIXER_QUESTION_ROUTE", "FIXER_NAS_RUNNER_UTC_OFFSET",
        "FIXER_OAUTH_REDIRECT_HOSTS")),
    ("switches", "스위치", ("FIXER_ENABLED", "FIXER_DISPATCH", "FIXER_MIU_FIRST_EVENTS", "FIXER_PENDING_PUBLIC_AGENTS")),
    ("models", "모델 이름", ("FIXER_SPEC_LLM_MODEL", "FIXER_QA_LLM_MODEL")),
)
# FIXER_TELEGRAM_CHAT_ID is in config.SECRET_KEYS, so the store refuses it: it shows only in the secret list.
KEYS: tuple[str, ...] = tuple(k for _, _, ks in GROUPS for k in ks if k in settings_store.ALLOWED_KEYS)

_NONNEG_INT = ("FIXER_ATTACHMENT_MAX_BYTES", "FIXER_ATTACHMENT_MAX_COUNT", "FIXER_ATTACHMENT_TTL_SECONDS",
               "FIXER_ATTACHMENT_INLINE_MAX_BYTES", "FIXER_MUSE_ANSWER_TIMEOUT_MIN")


def _extra_error(key: str, value: str) -> str:
    """Checks that config.validate does not cover. Returns an error sentence or ''."""
    if key == "FIXER_MIU_FIRST_EVENTS":
        return "" if value in ("0", "1") else "0 또는 1이어야 합니다."
    if key in _NONNEG_INT:
        return "" if value.isdigit() else "0 이상의 정수여야 합니다."
    if key.endswith("_URL") and not value.startswith(("http://", "https://")):
        return "http:// 또는 https://로 시작해야 합니다."
    return ""


def validate(key: str, value: str) -> str:
    """Error sentence for a bad value, '' when it is fine. Does not write."""
    if key in config.validate({key: value}):
        return "허용되지 않는 값입니다."
    return _extra_error(key, value)


def groups() -> list[dict]:
    return [{"id": gid, "label": label,
             "items": [{"key": k, "value": settings_store.get(k), "source": settings_store.source(k)}
                       for k in keys if k in settings_store.ALLOWED_KEYS]}
            for gid, label, keys in GROUPS]


def secrets_view() -> list[dict]:
    """Names with set/empty and the first 4 hex of sha256. The value itself never leaves this function."""
    rows = []
    for k in config.SECRET_KEYS:
        v = os.environ.get(k, "")
        rows.append({"key": k, "set": bool(v), "hash4": hashlib.sha256(v.encode()).hexdigest()[:4] if v else ""})
    return rows


def apply(form: dict[str, str]) -> tuple[list[str], dict[str, str]]:
    """Save changed fields. Returns (saved keys, {key: error}). A blank field or one equal to the
    current effective value is skipped; an invalid one is not saved."""
    saved: list[str] = []
    errors: dict[str, str] = {}
    for key in KEYS:
        raw = form.get(key)
        value = (raw or "").strip()
        if not value or value == settings_store.get(key):
            continue
        err = validate(key, value)
        if not err:
            try:
                settings_store.set(key, value)
            except settings_store.SettingsError as e:
                err = str(e)
        if err:
            errors[key] = err
        else:
            saved.append(key)
    return saved, errors


def reset(key: str) -> bool:
    """Delete the db row. False when the key is not an editable setting."""
    if key not in KEYS:
        return False
    settings_store.delete(key)
    return True
