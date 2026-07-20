"""Phase 8 §4.5: error tracking (Sentry, both apps) + structured JSON
logging with trip_id correlation ids. Both are opt-in via env -- neither is
a hard requirement to boot, matching this repo's "no paid vendor lock-in"
posture (Sentry's free tier or nothing).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from app.security.pii_scrub import scrub_text
from app.settings import settings

_RESERVED_LOG_RECORD_KEYS = {
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename", "module", "exc_info",
    "exc_text", "stack_info", "lineno", "funcName", "created", "msecs", "relativeCreated", "thread",
    "threadName", "processName", "process", "message", "taskName",
}


class JsonFormatter(logging.Formatter):
    """Every field beyond the fixed set is whatever the call site passed via
    `extra=` (e.g. `trip_id`) -- that's the "correlation id" mechanism: no
    new logging framework, just structured `extra` fields surfaced as JSON."""

    def format(self, record: logging.LogRecord) -> str:
        message = scrub_text(record.getMessage())
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }
        for key, value in record.__dict__.items():
            if key not in _RESERVED_LOG_RECORD_KEYS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc_info"] = scrub_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_json_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    root.setLevel(level)
    # Append, never replace `root.handlers` wholesale -- pytest's `caplog`
    # fixture (and any other test harness) attaches its own handler to the
    # root logger, and clobbering the list would silently break its capture.
    if not any(isinstance(h, logging.StreamHandler) and isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        root.addHandler(handler)


def init_sentry() -> None:
    if not settings.SENTRY_DSN:
        return
    import sentry_sdk

    def _before_send(event: Any, _hint: dict[str, Any]) -> Any:
        # PII scrub as a last line of defense -- request bodies/messages
        # captured by the SDK's own integrations pass through here too.
        if "message" in event and isinstance(event["message"], str):
            event["message"] = scrub_text(event["message"])
        for entry in event.get("exception", {}).get("values", []) or []:
            if isinstance(entry.get("value"), str):
                entry["value"] = scrub_text(entry["value"])
        event.pop("request", None)  # drop raw request bodies/headers wholesale
        return event

    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.SENTRY_ENVIRONMENT,
        send_default_pii=False,
        before_send=_before_send,
        traces_sample_rate=0.0,
    )
