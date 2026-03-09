"""Structured logging configuration for OpenCrawl."""

import json
import logging
import sys
from typing import Any


class StructuredFormatter(logging.Formatter):
    """Format log records as key-value or JSON for structured logging."""

    def __init__(self, use_json: bool = False):
        super().__init__()
        self.use_json = use_json

    def format(self, record: logging.LogRecord) -> str:
        extras: dict[str, Any] = {
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            extras["exception"] = self.formatException(record.exc_info)

        # Add custom attributes (e.g. stage, run_id, issue_id)
        for key, value in record.__dict__.items():
            if key not in ("name", "msg", "args", "created", "filename", "funcName",
                          "levelname", "levelno", "lineno", "module", "msecs",
                          "pathname", "process", "processName", "relativeCreated",
                          "stack_info", "exc_info", "exc_text", "thread", "threadName",
                          "message", "taskName"):
                if value is not None:
                    extras[key] = value

        if self.use_json:
            return json.dumps(extras, default=str)
        parts = [f"level={extras['level']}", f"logger={extras['logger']}"]
        parts.append(f"message={repr(extras['message'])}")
        for k, v in extras.items():
            if k not in ("level", "logger", "message"):
                parts.append(f"{k}={repr(v)}")
        return " ".join(parts)


def configure_logging(
    level: int = logging.INFO,
    use_json: bool = False,
    stream: Any = None,
) -> None:
    """Configure root logger with structured formatter."""
    if stream is None:
        stream = sys.stderr
    handler = logging.StreamHandler(stream)
    handler.setFormatter(StructuredFormatter(use_json=use_json))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(level)
    # Prevent duplicate logs from crawlee etc.
    logging.getLogger("crawlee").setLevel(logging.WARNING)
