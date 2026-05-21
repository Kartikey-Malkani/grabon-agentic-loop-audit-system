from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.models.state import (
    Action,
    AgentState,
    FailureKind,
    RetryPolicy,
    ToolCallRecord,
)
from app.tools.errors import (
    FatalToolError,
    PersistentToolError,
    RateLimitError,
    SchemaValidationError,
    TimeoutError,
    TransientToolError,
)


@dataclass(slots=True)
class FailureClassifier:
    """Classifies tool/plan failures into retryable, persistent, or fatal buckets."""

    status_map: dict[int, FailureKind] | None = None

    def classify(self, error: Exception | str | dict[str, Any] | None) -> FailureKind:
        if error is None:
            return FailureKind.FATAL
        if isinstance(error, (RateLimitError, TimeoutError, TransientToolError)):
            return FailureKind.TRANSIENT
        if isinstance(error, (PersistentToolError, SchemaValidationError)):
            return FailureKind.PERSISTENT
        if isinstance(error, FatalToolError):
            return FailureKind.FATAL
        if isinstance(error, dict):
            if error.get("status_code") == 429:
                return FailureKind.TRANSIENT
            if error.get("status_code") == 404:
                return FailureKind.PERSISTENT
            if error.get("schema_error"):
                return FailureKind.PERSISTENT
            if error.get("budget_exceeded"):
                return FailureKind.FATAL
        text = str(error).lower()
        if (
            "429" in text
            or "timeout" in text
            or "temporar" in text
            or "rate limit" in text
        ):
            return FailureKind.TRANSIENT
        if (
            "404" in text
            or "not found" in text
            or "schema" in text
            or "invalid payload" in text
        ):
            return FailureKind.PERSISTENT
        if "budget" in text or "fatal" in text or "unauthorized" in text:
            return FailureKind.FATAL
        return FailureKind.FATAL


@dataclass(slots=True)
class BackoffStrategy:
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 8.0
    jitter_ratio: float = 0.2

    def delay_for(self, attempt: int, policy: RetryPolicy | None = None) -> float:
        policy = policy or RetryPolicy()
        delay = min(
            policy.initial_backoff_seconds * (2 ** max(attempt - 1, 0)),
            policy.max_backoff_seconds,
        )
        jitter = delay * policy.jitter_ratio * random.random()
        return min(delay + jitter, policy.max_backoff_seconds)


@dataclass(slots=True)
class RecoveryManager:
    classifier: FailureClassifier = field(default_factory=FailureClassifier)
    backoff: BackoffStrategy = field(default_factory=BackoffStrategy)

    def record_failure(
        self,
        state: AgentState,
        action: Action,
        error: Exception | str | dict[str, Any],
        attempt: int,
    ) -> tuple[FailureKind, ToolCallRecord]:
        failure_kind = self.classifier.classify(error)
        record = ToolCallRecord(
            tool_name=action.tool_name,
            finished_at=datetime.now(timezone.utc),
            success=False,
            attempt=attempt,
            error=str(error),
            input_payload=action.arguments,
        )
        state.tool_history.append(record)
        state.failed_tools.append(action.tool_name)
        state.failure_count += 1
        state.retry_counts[action.tool_name] = (
            state.retry_counts.get(action.tool_name, 0) + 1
        )
        state.reasoning_trace.append(
            f"failure[{failure_kind.value}]::{action.tool_name}::{error}"
        )
        state.mark_updated()
        return failure_kind, record

    async def sleep_before_retry(self, action: Action, attempt: int) -> float:
        delay = self.backoff.delay_for(attempt, action.retry_policy)
        await asyncio.sleep(delay)
        return delay

    def partial_report(self, state: AgentState, reason: str) -> dict[str, Any]:
        return {
            "merchant_id": state.merchant_id,
            "merchant_name": state.current_merchant or state.merchant_name,
            "reason": reason,
            "completed_actions": list(state.completed_actions),
            "failed_tools": list(state.failed_tools),
            "observations": list(state.observations),
            "failure_count": state.failure_count,
            "tool_calls": len(state.tool_history),
        }
