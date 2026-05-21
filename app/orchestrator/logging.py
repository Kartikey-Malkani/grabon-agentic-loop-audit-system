from __future__ import annotations

import json
import logging
from dataclasses import asdict, is_dataclass
from typing import Any

from rich.logging import RichHandler


class JsonEventFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if hasattr(record, "event"):
            event = getattr(record, "event")
            if is_dataclass(event):
                payload["event"] = asdict(event)
            elif isinstance(event, dict):
                payload["event"] = event
            else:
                payload["event"] = str(event)
        return json.dumps(payload, default=str)


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    root = logging.getLogger("grabon.agent")
    if not root.handlers:
        handler = RichHandler(
            rich_tracebacks=True, show_time=False, show_level=False, show_path=False
        )
        handler.setFormatter(JsonEventFormatter())
        root.addHandler(handler)
    root.setLevel(level)
    root.propagate = False
    return root
