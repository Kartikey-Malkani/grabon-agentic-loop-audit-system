from __future__ import annotations

from typing import Any


class ToolError(Exception):
    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details = details or {}


class TransientToolError(ToolError):
    pass


class PersistentToolError(ToolError):
    pass


class FatalToolError(ToolError):
    pass


class RateLimitError(TransientToolError):
    pass


class TimeoutError(TransientToolError):
    pass


class SchemaValidationError(PersistentToolError):
    pass
