from __future__ import annotations

from pydantic import BaseModel, Field


class ToolInvocation(BaseModel):
    tool_name: str
    payload: dict[str, object] = Field(default_factory=dict)
