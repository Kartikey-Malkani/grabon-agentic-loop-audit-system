from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.models.state import AgentState
from app.orchestrator.loop import LoopEvent


@dataclass(slots=True)
class TimelineEntry:
    timestamp: datetime
    merchant: str
    phase: str
    step_index: int
    tool_name: str
    latency_ms: int
    success: bool | None
    decision: str | None
    token_estimate: int
    message: str


@dataclass(slots=True)
class MerchantView:
    merchant_name: str
    current_phase: str
    current_tool: str
    classification: str
    retries: int
    fallback_history: list[str]
    confidence: float
    completed: bool
    failed: bool
    halt_reason: str | None
    runtime_seconds: float


@dataclass(slots=True)
class ToolMetrics:
    tool_name: str
    success_count: int = 0
    failure_count: int = 0
    total_latency_ms: int = 0
    retry_events: int = 0
    timeout_count: int = 0

    @property
    def avg_latency_ms(self) -> float:
        total_calls = self.success_count + self.failure_count
        if total_calls == 0:
            return 0.0
        return round(self.total_latency_ms / total_calls, 2)

    @property
    def retry_frequency(self) -> float:
        total_calls = self.success_count + self.failure_count
        if total_calls == 0:
            return 0.0
        return round(self.retry_events / total_calls, 3)


@dataclass(slots=True)
class RecoveryEvent:
    timestamp: datetime
    merchant: str
    kind: str
    details: str


@dataclass(slots=True)
class GlobalSummary:
    active_merchants: int
    completed_merchants: int
    failed_merchants: int
    current_phase: str
    total_runtime_s: float
    tool_calls: int
    retry_count: int
    fallback_count: int
    token_estimate: int
    estimated_cost_usd: float
    merchant_throughput_per_min: float
    partial_completion_pct: float
    avg_retries_per_merchant: float
    halt_reasons: dict[str, int]
    budget_tool_calls_used: int
    budget_tool_calls_limit: int
    budget_tokens_used: int
    budget_tokens_limit: int


class ObservabilityStore:
    """Aggregates real loop events into dashboard-ready observability metrics."""

    def __init__(
        self,
        *,
        max_timeline: int = 300,
        max_recovery_events: int = 200,
        usd_per_token: float = 0.000002,
    ) -> None:
        self.usd_per_token = usd_per_token
        self.started_at = datetime.now(timezone.utc)
        self.timeline: deque[TimelineEntry] = deque(maxlen=max_timeline)
        self.recovery_events: deque[RecoveryEvent] = deque(maxlen=max_recovery_events)
        self.merchants: dict[str, MerchantView] = {}
        self.tool_metrics: dict[str, ToolMetrics] = {}
        self.halt_reasons: dict[str, int] = defaultdict(int)
        self.completed_merchants: set[str] = set()
        self.failed_merchants: set[str] = set()
        self.active_merchants: set[str] = set()
        self._last_phase: str = "PLAN"
        self._merchant_metrics: dict[str, dict[str, int | float]] = {}
        self._merchant_partial_reports: set[str] = set()

        self.total_tool_calls = 0
        self.total_retries = 0
        self.total_fallbacks = 0
        self.total_tokens = 0
        self.partial_reports = 0

        self.total_budget_tool_calls = 0
        self.total_budget_tool_calls_limit = 0
        self.total_budget_tokens = 0
        self.total_budget_tokens_limit = 0

    def ingest(self, event: LoopEvent, state: AgentState) -> None:
        self._last_phase = event.phase.value
        merchant = event.merchant_name
        self.active_merchants.add(merchant)

        self._update_merchant_metrics(merchant, state)
        self._recompute_global_totals()
        self._update_merchant_view(merchant, state)
        self._update_tool_metrics(event)
        self._update_timeline(event)
        self._update_recovery_events(event)
        self._update_merchant_completion(state)

    def summary(self) -> GlobalSummary:
        runtime_seconds = (datetime.now(timezone.utc) - self.started_at).total_seconds()
        completed = len(self.completed_merchants)
        throughput = round((completed / max(runtime_seconds / 60.0, 1e-6)), 2)
        partial_pct = round(
            (self.partial_reports / max(len(self._merchant_metrics), 1)) * 100.0, 2
        )
        avg_retries = round(self.total_retries / max(len(self.merchants), 1), 3)
        return GlobalSummary(
            active_merchants=len(self.active_merchants),
            completed_merchants=completed,
            failed_merchants=len(self.failed_merchants),
            current_phase=self._last_phase,
            total_runtime_s=round(runtime_seconds, 2),
            tool_calls=self.total_tool_calls,
            retry_count=self.total_retries,
            fallback_count=self.total_fallbacks,
            token_estimate=self.total_tokens,
            estimated_cost_usd=round(self.total_tokens * self.usd_per_token, 4),
            merchant_throughput_per_min=throughput,
            partial_completion_pct=partial_pct,
            avg_retries_per_merchant=avg_retries,
            halt_reasons=dict(self.halt_reasons),
            budget_tool_calls_used=self.total_budget_tool_calls,
            budget_tool_calls_limit=self.total_budget_tool_calls_limit,
            budget_tokens_used=self.total_budget_tokens,
            budget_tokens_limit=self.total_budget_tokens_limit,
        )

    def latest_timeline(self, limit: int = 14) -> list[TimelineEntry]:
        return list(self.timeline)[-limit:]

    def latest_recovery_events(self, limit: int = 12) -> list[RecoveryEvent]:
        return list(self.recovery_events)[-limit:]

    def merchant_rows(self) -> list[MerchantView]:
        return sorted(self.merchants.values(), key=lambda item: item.merchant_name)

    def tool_rows(self) -> list[ToolMetrics]:
        return sorted(self.tool_metrics.values(), key=lambda item: item.tool_name)

    def _update_merchant_metrics(self, merchant: str, state: AgentState) -> None:
        self._merchant_metrics[merchant] = {
            "tool_calls": state.budget_usage.tool_calls,
            "tokens": state.budget_usage.token_estimate,
            "retries": sum(state.retry_counts.values()),
            "fallbacks": len(state.fallback_history),
            "budget_call_limit": state.budget.max_tool_calls,
            "budget_token_limit": state.budget.max_tokens,
        }
        if state.partial_report:
            self._merchant_partial_reports.add(merchant)

    def _recompute_global_totals(self) -> None:
        self.total_tool_calls = int(
            sum(item.get("tool_calls", 0) for item in self._merchant_metrics.values())
        )
        self.total_tokens = int(
            sum(item.get("tokens", 0) for item in self._merchant_metrics.values())
        )
        self.total_retries = int(
            sum(item.get("retries", 0) for item in self._merchant_metrics.values())
        )
        self.total_fallbacks = int(
            sum(item.get("fallbacks", 0) for item in self._merchant_metrics.values())
        )
        self.total_budget_tool_calls = self.total_tool_calls
        self.total_budget_tokens = self.total_tokens
        self.total_budget_tool_calls_limit = int(
            sum(
                item.get("budget_call_limit", 0)
                for item in self._merchant_metrics.values()
            )
        )
        self.total_budget_tokens_limit = int(
            sum(
                item.get("budget_token_limit", 0)
                for item in self._merchant_metrics.values()
            )
        )
        self.partial_reports = len(self._merchant_partial_reports)

    def _update_merchant_view(self, merchant: str, state: AgentState) -> None:
        retries = sum(state.retry_counts.values())
        confidence = max(state.confidence_scores.values(), default=0.0)
        classification = "-"
        if state.merchant_classifications:
            fresh = state.merchant_classifications.get("fresh_count", 0)
            stale = state.merchant_classifications.get("stale_count", 0)
            missing = state.merchant_classifications.get("missing_count", 0)
            updated = state.merchant_classifications.get("updated_count", 0)
            classification = f"F:{fresh} S:{stale} M:{missing} U:{updated}"

        self.merchants[merchant] = MerchantView(
            merchant_name=merchant,
            current_phase=state.current_phase.value,
            current_tool=(
                state.current_action.tool_name if state.current_action else "-"
            ),
            classification=classification,
            retries=retries,
            fallback_history=list(state.fallback_history),
            confidence=round(confidence, 2),
            completed=state.finished,
            failed=state.halted
            and bool(
                state.halt_reason and "completed" not in state.halt_reason.lower()
            ),
            halt_reason=state.halt_reason,
            runtime_seconds=round(state.budget_usage.runtime_seconds, 2),
        )

    def _update_tool_metrics(self, event: LoopEvent) -> None:
        if event.event_type not in {"tool-success", "tool-failure"}:
            return

        payload = event.payload
        tool_name = str(payload.get("tool_name") or "unknown_tool")
        latency = int(payload.get("latency_ms") or 0)
        retry_count = int(payload.get("retry_count") or 0)

        metrics = self.tool_metrics.setdefault(
            tool_name, ToolMetrics(tool_name=tool_name)
        )
        metrics.total_latency_ms += latency
        if event.event_type == "tool-success":
            metrics.success_count += 1
        else:
            metrics.failure_count += 1
            error_blob = str(payload.get("payload", {})).lower()
            if "timeout" in error_blob:
                metrics.timeout_count += 1
        if retry_count > 0:
            metrics.retry_events += 1

    def _update_timeline(self, event: LoopEvent) -> None:
        payload = event.payload
        tool_name = "-"
        if event.event_type in {"tool-success", "tool-failure"}:
            tool_name = str(payload.get("tool_name") or "-")
        elif event.event_type == "planned":
            tool_name = str(payload.get("action", {}).get("tool_name") or "-")
        elif event.event_type == "decide":
            obs = payload.get("observation", {})
            tool_name = str(obs.get("tool_name") or "-")

        success: bool | None = None
        if event.event_type == "tool-success":
            success = True
        elif event.event_type == "tool-failure":
            success = False

        decision: str | None = None
        if event.event_type == "decide":
            decision = self._normalize_enum_name(
                payload.get("decision", {}).get("decision")
            )

        token_estimate = 0
        if event.event_type in {"tool-success", "tool-failure"}:
            token_estimate = int(payload.get("token_estimate") or 0)
        elif event.event_type == "decide":
            token_estimate = int(payload.get("budget", {}).get("token_estimate") or 0)

        self.timeline.append(
            TimelineEntry(
                timestamp=event.timestamp,
                merchant=event.merchant_name,
                phase=event.phase.value,
                step_index=event.step_index,
                tool_name=tool_name,
                latency_ms=int(
                    payload.get("latency_ms") or payload.get("step_latency_ms") or 0
                ),
                success=success,
                decision=decision,
                token_estimate=token_estimate,
                message=event.message,
            )
        )

    def _update_recovery_events(self, event: LoopEvent) -> None:
        if event.event_type == "decide":
            decision_payload = event.payload.get("decision", {})
            decision_name = self._normalize_enum_name(decision_payload.get("decision"))
            if decision_name in {"RETRY", "REPLAN", "FALLBACK", "DEGRADE"}:
                self.recovery_events.append(
                    RecoveryEvent(
                        timestamp=event.timestamp,
                        merchant=event.merchant_name,
                        kind=decision_name,
                        details=str(decision_payload.get("rationale") or event.message),
                    )
                )
        if event.event_type == "halt":
            reason = str(event.message)
            kind = "BUDGET_HALT" if "budget" in reason.lower() else "HALT"
            self.recovery_events.append(
                RecoveryEvent(
                    timestamp=event.timestamp,
                    merchant=event.merchant_name,
                    kind=kind,
                    details=reason,
                )
            )

    def _update_merchant_completion(self, state: AgentState) -> None:
        merchant = state.current_merchant or state.merchant_name
        if state.halted:
            self.completed_merchants.add(merchant)
            if merchant in self.active_merchants:
                self.active_merchants.remove(merchant)
        if state.halted and state.halt_reason:
            self.halt_reasons[state.halt_reason] += 1
            lowered = state.halt_reason.lower()
            if "classification completed" not in lowered and "completed" not in lowered:
                self.failed_merchants.add(merchant)

    def _normalize_enum_name(self, value: Any) -> str:
        text = str(value or "").strip()
        if "." in text:
            return text.split(".")[-1]
        return text
