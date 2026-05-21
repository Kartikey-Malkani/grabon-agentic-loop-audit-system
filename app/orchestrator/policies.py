from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.models.state import (
    Action,
    AgentPhase,
    AgentState,
    DecisionKind,
    FailureKind,
    LoopDecision,
    StepRecord,
)


@dataclass(slots=True)
class TransitionGuard:
    """Pure transition checks that keep the loop bounded and valid."""

    def can_continue(self, state: AgentState) -> tuple[bool, str | None]:
        if state.halted:
            return False, "state already halted"
        if state.failure_count >= state.budget.max_failures:
            return False, "failure budget exceeded"
        if len(state.tool_history) >= state.budget.max_tool_calls:
            return False, "tool-call budget exceeded"
        if len(state.step_history) >= state.budget.max_iterations:
            return False, "iteration budget exceeded"
        return True, None

    def is_terminal(self, state: AgentState) -> bool:
        return (
            state.current_phase in {AgentPhase.HALT, AgentPhase.ERROR} or state.finished
        )


@dataclass(slots=True)
class DecisionPolicy:
    """Maps observations and failure classes to the next loop transition."""

    def decide(
        self,
        state: AgentState,
        failure_kind: FailureKind | None = None,
        tool_name: str | None = None,
        observation: dict[str, Any] | None = None,
    ) -> LoopDecision:
        current_observation = state.current_observation
        if state.failure_count >= state.budget.max_failures:
            return self._halt("failure budget reached")
        if len(state.step_history) >= state.budget.max_iterations:
            return self._halt("iteration budget reached")
        if (
            current_observation
            and current_observation.recovery_signal == "impossible_merchant"
        ):
            return LoopDecision(
                decision=DecisionKind.DEGRADE,
                next_phase=AgentPhase.HALT,
                rationale="merchant appears impossible; generating partial report",
                should_stop=True,
            )
        if observation and observation.get("merchant_complete"):
            return LoopDecision(
                decision=DecisionKind.HALT,
                next_phase=AgentPhase.HALT,
                rationale="merchant audit completed",
                should_stop=True,
            )
        if (
            current_observation
            and current_observation.tool_name == "compare_db_tool"
            and current_observation.success
        ):
            return LoopDecision(
                decision=DecisionKind.HALT,
                next_phase=AgentPhase.HALT,
                rationale="deal classification completed from compare_db_tool",
                should_stop=True,
            )
        if current_observation and current_observation.tool_name in {
            "fetch_html_tool",
            "google_cache_tool",
            "js_render_tool",
        }:
            if not current_observation.success:
                if current_observation.failure_kind == FailureKind.TRANSIENT:
                    return LoopDecision(
                        decision=DecisionKind.RETRY,
                        next_phase=AgentPhase.ACT,
                        rationale=f"transient failure on {current_observation.tool_name}; retrying",
                        should_retry=True,
                    )
                if current_observation.failure_kind == FailureKind.PERSISTENT:
                    fallback_tool = self._fallback_for(current_observation.tool_name)
                    if (
                        fallback_tool is not None
                        and fallback_tool != current_observation.tool_name
                    ):
                        return LoopDecision(
                            decision=DecisionKind.FALLBACK,
                            next_phase=AgentPhase.PLAN,
                            rationale=f"persistent failure on {current_observation.tool_name}; switching to fallback {fallback_tool}",
                            fallback_tool=fallback_tool,
                        )
                    return LoopDecision(
                        decision=DecisionKind.REPLAN,
                        next_phase=AgentPhase.PLAN,
                        rationale=f"persistent failure on {current_observation.tool_name}; replanning",
                        should_replan=True,
                    )
            if current_observation.success and current_observation.confidence >= 0.75:
                return LoopDecision(
                    decision=DecisionKind.CONTINUE,
                    next_phase=AgentPhase.PLAN,
                    rationale=f"{current_observation.tool_name} succeeded; advancing pipeline",
                )
        if current_observation and current_observation.tool_name == "parse_html_tool":
            if (
                not current_observation.success
                and current_observation.failure_kind == FailureKind.PERSISTENT
            ):
                return LoopDecision(
                    decision=DecisionKind.REPLAN,
                    next_phase=AgentPhase.PLAN,
                    rationale="schema issues while parsing HTML; replanning extraction path",
                    should_replan=True,
                )
            if (
                current_observation.success
                and current_observation.payload.get("malformed_nodes", 0) > 0
            ):
                return LoopDecision(
                    decision=DecisionKind.CONTINUE,
                    next_phase=AgentPhase.PLAN,
                    rationale="parsed noisy HTML successfully; continue to extraction",
                )
        if (
            current_observation
            and current_observation.tool_name == "extract_deals_tool"
            and current_observation.success
        ):
            deal_count = len(current_observation.payload.get("deals", []))
            if deal_count == 0:
                return LoopDecision(
                    decision=DecisionKind.DEGRADE,
                    next_phase=AgentPhase.HALT,
                    rationale="no deals could be extracted; partial report only",
                    should_stop=True,
                )
            return LoopDecision(
                decision=DecisionKind.CONTINUE,
                next_phase=AgentPhase.PLAN,
                rationale=f"extracted {deal_count} deals; moving to comparison",
            )
        if (
            current_observation
            and current_observation.tool_name == "flaky_network_tool"
        ):
            if not current_observation.success:
                return LoopDecision(
                    decision=DecisionKind.RETRY,
                    next_phase=AgentPhase.ACT,
                    rationale="flaky network failure; retrying with backoff",
                    should_retry=True,
                )
        if failure_kind == FailureKind.TRANSIENT:
            return LoopDecision(
                decision=DecisionKind.RETRY,
                next_phase=AgentPhase.ACT,
                rationale=f"transient failure on {tool_name}; retrying",
                should_retry=True,
            )
        if failure_kind == FailureKind.PERSISTENT:
            fallback_tool = self._fallback_for(tool_name)
            if fallback_tool is not None:
                return LoopDecision(
                    decision=DecisionKind.FALLBACK,
                    next_phase=AgentPhase.PLAN,
                    rationale=f"persistent failure on {tool_name}; switching to fallback {fallback_tool}",
                    fallback_tool=fallback_tool,
                )
            return LoopDecision(
                decision=DecisionKind.REPLAN,
                next_phase=AgentPhase.PLAN,
                rationale=f"persistent failure on {tool_name}; replanning",
                should_replan=True,
            )
        if failure_kind == FailureKind.FATAL:
            return self._halt(f"fatal failure on {tool_name}")
        if state.failure_count >= max(1, state.budget.max_failures - 1):
            return LoopDecision(
                decision=DecisionKind.DEGRADE,
                next_phase=AgentPhase.HALT,
                rationale="graceful degradation triggered; generating partial report",
                should_stop=True,
            )
        return LoopDecision(
            decision=DecisionKind.CONTINUE,
            next_phase=AgentPhase.PLAN,
            rationale="continue planning with latest observations",
        )

    def _fallback_for(self, tool_name: str | None) -> str | None:
        fallback_map = {
            "fetch_html_tool": "google_cache_tool",
            "js_render_tool": "google_cache_tool",
            "parse_html_tool": "extract_deals_tool",
            "extract_deals_tool": "compare_db_tool",
        }
        if tool_name is None:
            return None
        return fallback_map.get(tool_name)

    def build_step_record(
        self,
        step_index: int,
        phase: AgentPhase,
        action: Action | None,
        token_estimate: int,
        latency_ms: int | None,
        decision: LoopDecision | None,
        note: str | None = None,
    ) -> StepRecord:
        return StepRecord(
            step_index=step_index,
            phase=phase,
            token_estimate=token_estimate,
            latency_ms=latency_ms,
            decision=decision.decision if decision else None,
            action=action,
            note=note,
            started_at=datetime.now(timezone.utc),
        )

    def _halt(self, rationale: str) -> LoopDecision:
        return LoopDecision(
            decision=DecisionKind.HALT,
            next_phase=AgentPhase.HALT,
            rationale=rationale,
            should_stop=True,
        )
