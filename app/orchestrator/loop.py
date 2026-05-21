from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.config import Settings
from app.models.state import (
    Action,
    AgentPhase,
    AgentState,
    DecisionKind,
    FailureKind,
    StepRecord,
    ToolCallRecord,
    ToolObservation,
)
from app.orchestrator.logging import configure_logging
from app.orchestrator.planner import ActionPlanner
from app.orchestrator.policies import DecisionPolicy, TransitionGuard
from app.orchestrator.recovery import RecoveryManager
from app.tools.base import ToolContext
from app.tools.errors import (
    FatalToolError,
    PersistentToolError,
    SchemaValidationError,
    TimeoutError,
    ToolError,
    TransientToolError,
)
from app.tools.registry import ToolRegistry


@dataclass(slots=True)
class LoopEvent:
    timestamp: datetime
    merchant_name: str
    step_index: int
    phase: AgentPhase
    event_type: str
    message: str
    payload: dict[str, Any] = field(default_factory=dict)


class AgentLoop:
    """Production-style async execution loop with explicit state transitions."""

    def __init__(
        self,
        settings: Settings,
        registry: ToolRegistry,
        planner: ActionPlanner | None = None,
        policy: DecisionPolicy | None = None,
        recovery: RecoveryManager | None = None,
        guard: TransitionGuard | None = None,
        logger: logging.Logger | None = None,
        event_listeners: list["LoopEventListener"] | None = None,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.planner = planner or ActionPlanner()
        self.policy = policy or DecisionPolicy()
        self.recovery = recovery or RecoveryManager()
        self.guard = guard or TransitionGuard()
        self.logger = logger or configure_logging()
        self.event_listeners = event_listeners or []

    def add_event_listener(self, listener: "LoopEventListener") -> None:
        self.event_listeners.append(listener)

    async def run_merchant(self, state: AgentState) -> AgentState:
        state.set_current_merchant(state.merchant_name)
        state.current_phase = AgentPhase.PLAN
        started = time.perf_counter()
        self._emit(state, "merchant-start", "starting merchant audit")

        while True:
            can_continue, reason = self.guard.can_continue(state)
            elapsed = time.perf_counter() - started
            state.budget_usage.runtime_seconds = elapsed
            if elapsed > state.budget.max_runtime_seconds:
                can_continue = False
                reason = "runtime budget exceeded"

            if not can_continue:
                state.halted = True
                state.halt_reason = reason
                state.current_phase = AgentPhase.HALT
                state.partial_report = self.recovery.partial_report(
                    state, reason or "budget limit"
                )
                state.final_summary = self._build_final_summary(state, halted=True)
                self._emit(
                    state,
                    "halt",
                    reason or "budget limit reached",
                    {"report": state.partial_report, "summary": state.final_summary},
                )
                break

            if self.guard.is_terminal(state):
                break

            step_started = time.perf_counter()
            step_index = len(state.step_history) + 1
            state.budget_usage.iterations += 1
            state.current_phase = AgentPhase.PLAN
            self._emit(
                state,
                "phase-enter",
                "planning next action",
                {"step_index": step_index, "merchant": state.current_merchant},
            )

            action = self.planner.next_action(state)
            state.current_action = action
            state.plan.append(action.tool_name)
            state.reasoning_trace.append(f"plan::{action.tool_name}")
            self._emit(
                state,
                "planned",
                "action selected",
                {"action": action.model_dump(mode="python")},
            )

            state.current_phase = AgentPhase.ACT
            observation, action_latency_ms = await self._act(state, action, step_index)

            state.current_phase = AgentPhase.OBSERVE
            observation = self._observe(state, action, observation, action_latency_ms)

            state.current_phase = AgentPhase.DECIDE
            decision = self.policy.decide(
                state,
                failure_kind=observation.failure_kind,
                tool_name=action.tool_name,
                observation=observation.model_dump(mode="python"),
            )
            state.decisions.append(decision)

            step_latency_ms = int((time.perf_counter() - step_started) * 1000)
            state.step_history.append(
                StepRecord(
                    step_index=step_index,
                    phase=AgentPhase.DECIDE,
                    finished_at=datetime.now(timezone.utc),
                    latency_ms=step_latency_ms,
                    token_estimate=state.token_estimate,
                    decision=decision.decision,
                    action=action,
                    note=decision.rationale,
                )
            )
            self._emit(
                state,
                "decide",
                decision.rationale,
                {
                    "decision": decision.model_dump(mode="python"),
                    "observation": observation.model_dump(mode="python"),
                    "step_latency_ms": step_latency_ms,
                    "budget": state.budget_usage.model_dump(mode="python"),
                },
            )

            if decision.should_stop:
                state.halted = True
                state.current_phase = AgentPhase.HALT
                state.halt_reason = decision.rationale
                state.partial_report = self.recovery.partial_report(
                    state, decision.rationale
                )
                state.final_summary = self._build_final_summary(state, halted=True)
                self._emit(
                    state,
                    "halt",
                    decision.rationale,
                    {
                        "decision": decision.model_dump(mode="python"),
                        "report": state.partial_report,
                        "summary": state.final_summary,
                    },
                )
                break

            if decision.should_replan:
                state.current_phase = AgentPhase.PLAN
                continue

            if decision.should_retry:
                await self.recovery.sleep_before_retry(
                    action, state.retry_counts.get(action.tool_name, 1)
                )
                state.current_phase = AgentPhase.ACT
                continue

            if decision.decision == DecisionKind.FALLBACK and decision.fallback_tool:
                state.fallback_history.append(
                    f"{action.tool_name}->{decision.fallback_tool}"
                )
                state.current_phase = AgentPhase.PLAN
                continue

            state.current_phase = AgentPhase.PLAN

        state.finished = True
        state.budget_usage.runtime_seconds = time.perf_counter() - started
        if not state.final_summary:
            state.final_summary = self._build_final_summary(state, halted=state.halted)
        state.mark_updated()
        return state

    async def run_batch(self, merchants: list[tuple[str, str]]) -> list[AgentState]:
        results: list[AgentState] = []
        for merchant_id, merchant_name in merchants:
            state = AgentState(merchant_id=merchant_id, merchant_name=merchant_name)
            try:
                results.append(await self.run_merchant(state))
            except Exception as exc:
                state.halted = True
                state.current_phase = AgentPhase.ERROR
                state.halt_reason = str(exc)
                state.partial_report = self.recovery.partial_report(state, str(exc))
                state.final_summary = self._build_final_summary(state, halted=True)
                self._emit(
                    state, "error", "merchant failed unexpectedly", {"error": str(exc)}
                )
                results.append(state)
        return results

    async def _act(
        self, state: AgentState, action: Action, step_index: int
    ) -> tuple[ToolObservation, int]:
        started = time.perf_counter()
        tool_name = action.tool_name
        retry_count = state.retry_counts.get(tool_name, 0)
        try:
            tool = self.registry.create(tool_name)
            validated_input = tool.spec.input_schema.model_validate(action.arguments)
            context = ToolContext(
                run_id=str(state.run_id),
                merchant_id=state.merchant_id,
                merchant_name=state.current_merchant or state.merchant_name,
                timeout_seconds=action.timeout_seconds,
                metadata={
                    "step_index": step_index,
                    "retry_count": retry_count,
                    "expected_output": action.expected_output,
                    "fallback_history": list(state.fallback_history),
                },
            )
            response = await tool.run(validated_input, context)
            latency_ms = int((time.perf_counter() - started) * 1000)
            payload = response.model_dump(mode="python")
            state.budget_usage.tool_calls += 1
            state.budget_usage.token_estimate += (
                response.token_estimate or self._estimate_tokens(action, payload)
            )
            state.token_estimate = state.budget_usage.token_estimate
            state.completed_actions.append(tool_name)
            state.tool_outputs[tool_name] = payload
            state.tool_history.append(
                ToolCallRecord(
                    tool_name=tool_name,
                    finished_at=datetime.now(timezone.utc),
                    success=True,
                    latency_ms=latency_ms,
                    attempt=retry_count + 1,
                    input_payload=action.arguments,
                    output_payload=payload,
                )
            )
            observation = self._build_observation(
                action,
                success=True,
                payload=payload,
                latency_ms=latency_ms,
                retry_count=retry_count,
                failure_kind=None,
                confidence=float(payload.get("confidence", 0.0) or 0.0),
                recovery_signal=self._recovery_signal_for_success(tool_name, payload),
            )
            self._emit(
                state,
                "tool-success",
                f"{tool_name} completed",
                observation.model_dump(mode="python"),
            )
            return observation, latency_ms
        except (
            SchemaValidationError,
            PersistentToolError,
            TimeoutError,
            TransientToolError,
            FatalToolError,
            ToolError,
            Exception,
        ) as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            failure_kind, _ = self.recovery.record_failure(
                state, action, exc, retry_count + 1
            )
            state.budget_usage.failures += 1
            state.budget_usage.tool_calls += 1
            state.token_estimate = state.budget_usage.token_estimate
            observation = self._build_observation(
                action,
                success=False,
                payload={"error": str(exc), "details": getattr(exc, "details", {})},
                latency_ms=latency_ms,
                retry_count=retry_count,
                failure_kind=failure_kind,
                confidence=0.0,
                recovery_signal=self._recovery_signal_for_failure(
                    action.tool_name, failure_kind, exc
                ),
            )
            state.tool_history.append(
                ToolCallRecord(
                    tool_name=tool_name,
                    finished_at=datetime.now(timezone.utc),
                    success=False,
                    latency_ms=latency_ms,
                    attempt=retry_count + 1,
                    error=str(exc),
                    input_payload=action.arguments,
                    output_payload=observation.model_dump(mode="python"),
                )
            )
            self._emit(
                state,
                "tool-failure",
                f"{tool_name} failed",
                observation.model_dump(mode="python"),
            )
            return observation, latency_ms

    def _observe(
        self,
        state: AgentState,
        action: Action,
        observation: ToolObservation,
        latency_ms: int,
    ) -> ToolObservation:
        state.current_observation = observation
        state.observations.append(
            json.dumps(observation.model_dump(mode="python"), default=str)
        )
        state.reasoning_trace.append(
            f"observe::{action.tool_name}::{observation.success}"
        )
        state.confidence_scores[action.tool_name] = observation.confidence
        state.tool_outputs[action.tool_name] = observation.payload

        if action.tool_name == "extract_deals_tool" and observation.success:
            state.extracted_deals = list(observation.payload.get("deals", []))
        if action.tool_name == "compare_db_tool" and observation.success:
            state.merchant_classifications = observation.payload
            state.merchant_results = list(observation.payload.get("comparisons", []))

        self._emit(
            state,
            "observe",
            f"observed {action.tool_name}",
            {
                "observation": observation.model_dump(mode="python"),
                "latency_ms": latency_ms,
                "confidence_scores": dict(state.confidence_scores),
                "fallback_history": list(state.fallback_history),
            },
        )
        return observation

    def _build_observation(
        self,
        action: Action,
        *,
        success: bool,
        payload: dict[str, Any],
        latency_ms: int,
        retry_count: int,
        failure_kind: FailureKind | None,
        confidence: float,
        recovery_signal: str | None,
    ) -> ToolObservation:
        return ToolObservation(
            tool_name=action.tool_name,
            success=success,
            latency_ms=latency_ms,
            token_estimate=self._payload_token_estimate(payload),
            confidence=confidence,
            output_summary=self._summarize_payload(action.tool_name, payload),
            payload=payload,
            retry_count=retry_count,
            failure_kind=failure_kind,
            recovery_signal=recovery_signal,
        )

    def _recovery_signal_for_failure(
        self, tool_name: str, failure_kind: FailureKind, exc: Exception
    ) -> str | None:
        text = str(exc).lower()
        if (
            tool_name in {"fetch_html_tool", "google_cache_tool", "js_render_tool"}
            and failure_kind == FailureKind.PERSISTENT
        ):
            return "fallback_required"
        if tool_name == "parse_html_tool" and failure_kind == FailureKind.PERSISTENT:
            return "replan_required"
        if "no deal patterns" in text or "unable to parse" in text:
            return "impossible_merchant"
        return None

    def _recovery_signal_for_success(
        self, tool_name: str, payload: dict[str, Any]
    ) -> str | None:
        if tool_name == "extract_deals_tool" and not payload.get("deals"):
            return "impossible_merchant"
        if (
            tool_name == "compare_db_tool"
            and payload.get("missing_count", 0) > 0
            and payload.get("fresh_count", 0) == 0
        ):
            return "partial_report"
        return None

    def _summarize_payload(self, tool_name: str, payload: dict[str, Any]) -> str:
        if tool_name == "fetch_html_tool":
            return f"fetched html length={payload.get('content_length', 0)}"
        if tool_name == "parse_html_tool":
            return f"parsed sections={len(payload.get('sections', []))} malformed={payload.get('malformed_nodes', 0)}"
        if tool_name == "extract_deals_tool":
            return f"extracted deals={len(payload.get('deals', []))}"
        if tool_name == "compare_db_tool":
            return (
                f"classification fresh={payload.get('fresh_count', 0)} stale={payload.get('stale_count', 0)} "
                f"missing={payload.get('missing_count', 0)} updated={payload.get('updated_count', 0)}"
            )
        if tool_name == "google_cache_tool":
            return f"cache age_days={payload.get('cache_age_days', 0)}"
        if tool_name == "js_render_tool":
            return f"rendered nodes={payload.get('dom_nodes', 0)}"
        if tool_name == "flaky_network_tool":
            return f"flaky network attempt={payload.get('attempt', 0)}"
        return json.dumps(payload, default=str)[:180]

    def _payload_token_estimate(self, payload: dict[str, Any]) -> int:
        return max(24, len(json.dumps(payload, default=str)) // 4)

    def _estimate_tokens(self, action: Action, payload: dict[str, Any]) -> int:
        return max(
            32,
            len(json.dumps(action.arguments, default=str)) // 4
            + len(json.dumps(payload, default=str)) // 8,
        )

    def _build_final_summary(
        self, state: AgentState, *, halted: bool
    ) -> dict[str, Any]:
        return {
            "merchant_id": state.merchant_id,
            "merchant_name": state.current_merchant or state.merchant_name,
            "halted": halted,
            "halt_reason": state.halt_reason,
            "completed_actions": list(state.completed_actions),
            "failed_tools": list(state.failed_tools),
            "retry_counts": dict(state.retry_counts),
            "fallback_history": list(state.fallback_history),
            "confidence_scores": dict(state.confidence_scores),
            "extracted_deals": list(state.extracted_deals),
            "merchant_classifications": state.merchant_classifications,
            "merchant_results": list(state.merchant_results),
            "tool_calls": len(state.tool_history),
            "failures": state.failure_count,
        }

    def _emit(
        self,
        state: AgentState,
        event_type: str,
        message: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        event = LoopEvent(
            timestamp=datetime.now(timezone.utc),
            merchant_name=state.current_merchant or state.merchant_name,
            step_index=len(state.step_history) + 1,
            phase=state.current_phase,
            event_type=event_type,
            message=message,
            payload=payload or {},
        )
        self.logger.info(message, extra={"event": event})
        for listener in self.event_listeners:
            try:
                listener(event, state)
            except Exception:
                self.logger.exception("event listener failed", extra={"event": event})


LoopEventListener = Callable[[LoopEvent, AgentState], None]
