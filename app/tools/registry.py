from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.tools.base import Tool, ToolError, ToolSpec


@dataclass(slots=True)
class RegisteredTool:
    spec: ToolSpec
    factory: Callable[[], Tool[Any, Any]]


class ToolRegistry:
    """In-memory registry for dynamic tool discovery and instantiation."""

    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(self, spec: ToolSpec, factory: Callable[[], Tool[Any, Any]]) -> None:
        if spec.name in self._tools:
            raise ToolError(f"Tool '{spec.name}' is already registered")
        self._tools[spec.name] = RegisteredTool(spec=spec, factory=factory)

    def has(self, tool_name: str) -> bool:
        return tool_name in self._tools

    def get_spec(self, tool_name: str) -> ToolSpec:
        try:
            return self._tools[tool_name].spec
        except KeyError as exc:
            raise ToolError(f"Unknown tool '{tool_name}'") from exc

    def create(self, tool_name: str) -> Tool[Any, Any]:
        try:
            return self._tools[tool_name].factory()
        except KeyError as exc:
            raise ToolError(f"Unknown tool '{tool_name}'") from exc

    def list_tools(self) -> list[ToolSpec]:
        return [registered.spec for registered in self._tools.values()]
