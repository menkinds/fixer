"""Application logging. Masks secret values."""

import logging
import os
import re
from typing import Mapping

from .config import SECRET_KEYS

MASK = "***"
_KV = re.compile(
    r"(?i)((?:token|secret|key|password|authorization)\w*\s*[=:]\s*)(\S+)"
)
_SIG = re.compile(r"(?i)([?&]sig=)[^\s&\"']+")
_TELEGRAM = re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{20,}\b")


class MaskingFilter(logging.Filter):
    """Replace secret values and secret-looking text in every log record."""

    def __init__(self, env: Mapping[str, str] | None = None) -> None:
        super().__init__()
        self._env = env

    def _secrets(self) -> list[str]:
        env = os.environ if self._env is None else self._env
        vals = [env.get(k, "") for k in SECRET_KEYS]
        return sorted({v for v in vals if v}, key=len, reverse=True)

    def mask(self, text: str) -> str:
        for val in self._secrets():
            text = text.replace(val, MASK)
        text = _TELEGRAM.sub(MASK, text)
        text = _SIG.sub(lambda m: m.group(1) + MASK, text)
        return _KV.sub(lambda m: m.group(1) + MASK, text)

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self.mask(record.getMessage())
        record.args = None
        if record.exc_info:
            # Render the traceback now so it can be masked.
            fmt = logging.Formatter()
            record.exc_text = self.mask(fmt.formatException(record.exc_info))
            record.exc_info = None
        return True


def get_logger(name: str = "fixer", env: Mapping[str, str] | None = None) -> logging.Logger:
    logger = logging.getLogger(name)
    if not any(isinstance(f, MaskingFilter) for f in logger.filters):
        logger.addFilter(MaskingFilter(env))
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        handler.addFilter(MaskingFilter(env))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger
