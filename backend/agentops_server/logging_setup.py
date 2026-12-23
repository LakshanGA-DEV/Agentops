"""Structured JSON logs. Messages pass through the same redaction used for traces."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

from .redaction import redact_text

_STANDARD = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime", "taskName"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "time": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
        }
        payload.update(
            {k: redact_text(v) if isinstance(v, str) else v for k, v in record.__dict__.items() if k not in _STANDARD}
        )
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("agentops")
    logger.handlers = [handler]
    logger.setLevel(level.upper())
    logger.propagate = False
