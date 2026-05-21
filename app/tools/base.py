from __future__ import annotations

import asyncio
import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

from app.tools.errors import FatalToolError, TimeoutError, ToolError

InputT = TypeVar("InputT", bound=BaseModel)
OutputT = TypeVar("OutputT", bound=BaseModel)


class ToolContext(BaseModel):
    run_id: str
    merchant_id: str
    merchant_name: str
    timeout_seconds: float = 30.0
    metadata: dict[str, Any] = Field(default_factory=dict)


class ToolSpec(BaseModel):
    name: str
    description: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    timeout_seconds: float = 30.0
    tags: list[str] = Field(default_factory=list)


class ToolTelemetry(BaseModel):
    tool_name: str
    merchant_id: str
    merchant_name: str
    success: bool = True
    latency_ms: int = 0
    token_estimate: int = 0
    confidence: float = 0.0
    source: str | None = None
    warnings: list[str] = Field(default_factory=list)


class Tool(ABC, Generic[InputT, OutputT]):
    """Base abstraction for all async tools used by the agent loop."""

    spec: ToolSpec

    def __init__(self, spec: ToolSpec) -> None:
        self.spec = spec

    @abstractmethod
    async def run(self, input_data: InputT, context: ToolContext) -> OutputT:
        raise NotImplementedError


class StructuredTool(Tool[InputT, OutputT], ABC):
    """Async tool base that measures latency, enforces timeouts, and logs structured events."""

    def __init__(self, spec: ToolSpec, logger: logging.Logger | None = None) -> None:
        super().__init__(spec)
        self.logger = logger or logging.getLogger("grabon.agent.tools")

    async def run(self, input_data: InputT, context: ToolContext) -> OutputT:
        started = time.perf_counter()
        self._log_event("start", context, {"input": self._safe_dump(input_data)})
        try:
            response = await asyncio.wait_for(
                self._execute(input_data, context),
                timeout=min(context.timeout_seconds, self.spec.timeout_seconds),
            )
        except asyncio.TimeoutError as exc:
            error = TimeoutError(
                f"{self.spec.name} timed out after {min(context.timeout_seconds, self.spec.timeout_seconds):.2f}s",
                details={
                    "tool_name": self.spec.name,
                    "timeout_seconds": min(
                        context.timeout_seconds, self.spec.timeout_seconds
                    ),
                },
            )
            self._log_event(
                "failure", context, {"error": str(error), "kind": "timeout"}
            )
            raise error from exc
        except ToolError:
            self._log_event("failure", context, {"error": "structured tool error"})
            raise
        except Exception as exc:  # pragma: no cover - defensive wrapper
            error = FatalToolError(
                f"{self.spec.name} failed unexpectedly",
                details={"tool_name": self.spec.name, "cause": str(exc)},
            )
            self._log_event("failure", context, {"error": str(error), "kind": "fatal"})
            raise error from exc

        latency_ms = int((time.perf_counter() - started) * 1000)
        response.tool_name = self.spec.name
        response.merchant_id = context.merchant_id
        response.merchant_name = context.merchant_name
        response.latency_ms = latency_ms
        if response.token_estimate <= 0:
            response.token_estimate = self.estimate_tokens(input_data, response)
        self._log_event(
            "success",
            context,
            {
                "latency_ms": latency_ms,
                "token_estimate": response.token_estimate,
                "confidence": response.confidence,
                "source": response.source,
            },
        )
        return response

    @abstractmethod
    async def _execute(self, input_data: InputT, context: ToolContext) -> OutputT:
        raise NotImplementedError

    def estimate_tokens(self, input_data: InputT, output_data: OutputT) -> int:
        payload_size = len(json.dumps(self._safe_dump(input_data), default=str)) + len(
            json.dumps(self._safe_dump(output_data), default=str)
        )
        return max(32, payload_size // 4)

    def _safe_dump(self, model: BaseModel) -> dict[str, Any]:
        return model.model_dump(mode="python")

    def _log_event(
        self, event_type: str, context: ToolContext, payload: dict[str, Any]
    ) -> None:
        self.logger.info(
            "%s",
            event_type,
            extra={
                "event": {
                    "tool_name": self.spec.name,
                    "merchant_id": context.merchant_id,
                    "merchant_name": context.merchant_name,
                    "event_type": event_type,
                    "payload": payload,
                }
            },
        )
