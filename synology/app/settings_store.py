"""App settings store: non-secret settings that the owner can change without a rebuild.

Read order for get(key): app_settings row (db) -> os.environ -> config.DEFAULTS -> "".
An empty string counts as "not set" at every step, like config._get.
Secrets (config.SECRET_KEYS) and infra keys (port, bind host, data dir) are never
read from or written to the db. Values are read on every call, so a change applies
without a restart.
"""

import os

from . import config, db

# Kept in .env only: the store must not override them.
INFRA_KEYS: tuple[str, ...] = ("FIXER_PORT", "FIXER_BIND_HOST", "FIXER_DATA_DIR")

ALLOWED_KEYS: frozenset[str] = frozenset(
    (set(config.DEFAULTS) | set(config.PLAIN_KEYS) | set(config.OPTIONAL_KEYS))
    - set(INFRA_KEYS) - set(config.SECRET_KEYS)
)

_TABLE = (
    "CREATE TABLE IF NOT EXISTS app_settings ("
    " key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)"
)


class SettingsError(ValueError):
    """A refused change: secret key, unknown key, or invalid value."""


def _db_value(key: str) -> str:
    """The stored value, or "". Never raises: a db problem falls back to env and defaults."""
    if key not in ALLOWED_KEYS:
        return ""
    try:
        conn = db.connect()
        try:
            conn.execute(_TABLE)
            r = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 - reading a setting must not break the caller
        return ""
    return r["value"] if r and r["value"] else ""


def get(key: str) -> str:
    val = _db_value(key)
    if val:
        return val
    val = os.environ.get(key, "")
    if val:
        return val
    return config.DEFAULTS.get(key, "")


def source(key: str) -> str:
    """Where get(key) comes from: "db", "env", "default" or "unset"."""
    if _db_value(key):
        return "db"
    if os.environ.get(key, ""):
        return "env"
    return "default" if config.DEFAULTS.get(key, "") else "unset"


def _check_key(key: str) -> None:
    if key in config.SECRET_KEYS:
        raise SettingsError(f"{key} is a secret and stays in .env")
    if key not in ALLOWED_KEYS:
        raise SettingsError(f"{key} is not a setting key that can be changed here")


def set(key: str, value: str) -> None:  # noqa: A001 - name given by the task
    _check_key(key)
    if not isinstance(value, str) or value == "":
        raise SettingsError("value must be a non-empty string; use delete() to unset")
    if key in config.validate({key: value}):
        raise SettingsError(f"invalid value for {key}")
    conn = db.connect()
    try:
        conn.execute(_TABLE)
        conn.execute(
            "INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, value, db._now()),
        )
        conn.commit()
    finally:
        conn.close()


def delete(key: str) -> None:
    _check_key(key)
    conn = db.connect()
    try:
        conn.execute(_TABLE)
        conn.execute("DELETE FROM app_settings WHERE key = ?", (key,))
        conn.commit()
    finally:
        conn.close()


class StoreEnv:
    """Read-only mapping for config.validate/load_settings: non-secret keys go through get()."""

    def get(self, key: str, default: str | None = None) -> str | None:
        if key in ALLOWED_KEYS:
            return get(key)
        return os.environ.get(key, default)
