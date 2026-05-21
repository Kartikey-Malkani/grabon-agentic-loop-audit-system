from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.models.state import AgentState, FailureKind


@dataclass(slots=True)
class ScenarioScore:
    scenario_id: str
    status: str
    messages: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class AggregateMetrics:
    total: int = 0
    passed: int = 0
    failed: int = 0
    warnings: int = 0
    success_rate: float = 0.0
    recovery_success_rate: float = 0.0
    average_retries: float = 0.0
    average_latency_ms: float = 0.0
    partial_completion_rate: float = 0.0
    fallback_frequency: float = 0.0
    tool_failure_distribution: dict[str, int] = field(default_factory=dict)


def _find_last_classification(state: AgentState) -> dict[str, Any]:
    if state.merchant_classifications:
        return state.merchant_classifications
    return {}


def score_scenario(
    scenario_id: str, state: AgentState | list[AgentState], expected: dict[str, Any]
) -> ScenarioScore:
    states = state if isinstance(state, list) else [state]
    messages: list[str] = []
    passed = True
    status = "PASS"

    if expected.get("all_halted") and not all(item.halted for item in states):
        passed = False
        messages.append("Expected all merchants to halt cleanly")

    if expected.get("partial_report") and not any(
        item.partial_report for item in states
    ):
        passed = False
        messages.append("Expected at least one partial report")

    halt_reason_contains = expected.get("halt_reason_contains")
    if halt_reason_contains and not any(
        halt_reason_contains.lower() in (item.halt_reason or "").lower()
        for item in states
    ):
        passed = False
        messages.append(f"Expected halt reason to include {halt_reason_contains!r}")

    failure_kind = expected.get("failure_kind")
    if failure_kind and not any(
        _has_failure_kind(item, failure_kind) for item in states
    ):
        passed = False
        messages.append(f"Expected failure kind {failure_kind}")

    uses_fallback = expected.get("uses_fallback")
    if uses_fallback and not any(item.fallback_history for item in states):
        passed = False
        messages.append("Expected fallback history to be populated")

    classification_contains = expected.get("classification_contains")
    if classification_contains:
        classification_blob = json_like(_find_last_classification(states[0]))
        if classification_contains.lower() not in classification_blob.lower():
            passed = False
            messages.append(
                f"Expected classification to contain {classification_contains!r}"
            )

    if not passed:
        status = "FAIL"
    elif messages:
        status = "WARNING"

    metrics = {
        "merchant_count": len(states),
        "tool_calls": sum(len(item.tool_history) for item in states),
        "failures": sum(item.failure_count for item in states),
        "retries": sum(sum(item.retry_counts.values()) for item in states),
        "fallbacks": sum(len(item.fallback_history) for item in states),
        "completed_actions": sum(len(item.completed_actions) for item in states),
        "partial_reports": sum(1 for item in states if item.partial_report),
        "final_phases": [item.current_phase.value for item in states],
        "failure_kinds": collect_failure_kinds(states),
        "average_latency_ms": average_latency(states),
    }
    return ScenarioScore(
        scenario_id=scenario_id, status=status, messages=messages, metrics=metrics
    )


def collect_failure_kinds(states: list[AgentState]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in states:
        for observation in item.observations:
            lowered = observation.lower()
            if "transient" in lowered:
                counts[FailureKind.TRANSIENT.value] = (
                    counts.get(FailureKind.TRANSIENT.value, 0) + 1
                )
            if "persistent" in lowered:
                counts[FailureKind.PERSISTENT.value] = (
                    counts.get(FailureKind.PERSISTENT.value, 0) + 1
                )
            if "fatal" in lowered:
                counts[FailureKind.FATAL.value] = (
                    counts.get(FailureKind.FATAL.value, 0) + 1
                )
    return counts


def _has_failure_kind(state: AgentState, failure_kind: str) -> bool:
    lowered_kind = failure_kind.lower()
    if any(lowered_kind in observation.lower() for observation in state.observations):
        return True
    return any(
        lowered_kind in (record.error or "").lower() for record in state.tool_history
    )


def average_latency(states: list[AgentState]) -> float:
    latencies: list[int] = []
    for item in states:
        latencies.extend(record.latency_ms or 0 for record in item.tool_history)
    if not latencies:
        return 0.0
    return round(sum(latencies) / len(latencies), 2)


def json_like(value: Any) -> str:
    return str(value)


def aggregate(
    scores: list[ScenarioScore],
    states_by_scenario: dict[str, list[AgentState] | AgentState],
) -> AggregateMetrics:
    total = len(scores)
    passed = sum(1 for score in scores if score.status == "PASS")
    warnings = sum(1 for score in scores if score.status == "WARNING")
    failed = sum(1 for score in scores if score.status == "FAIL")
    all_states = [
        state
        for state_value in states_by_scenario.values()
        for state in (state_value if isinstance(state_value, list) else [state_value])
    ]
    tool_failure_distribution: dict[str, int] = {}
    for state in all_states:
        for tool in state.failed_tools:
            tool_failure_distribution[tool] = tool_failure_distribution.get(tool, 0) + 1
    success_rate = round(passed / total, 3) if total else 0.0
    recovery_success_rate = round(
        sum(
            1
            for state in all_states
            if state.failure_count > 0
            and state.halted
            and not state.halt_reason == "runtime budget exceeded"
        )
        / max(1, sum(1 for state in all_states if state.failure_count > 0)),
        3,
    )
    average_retries = round(
        sum(sum(state.retry_counts.values()) for state in all_states)
        / max(1, len(all_states)),
        3,
    )
    average_latency_ms = round(
        sum(average_latency([state]) for state in all_states) / max(1, len(all_states)),
        2,
    )
    partial_completion_rate = round(
        sum(1 for state in all_states if state.partial_report)
        / max(1, len(all_states)),
        3,
    )
    fallback_frequency = round(
        sum(len(state.fallback_history) for state in all_states)
        / max(1, len(all_states)),
        3,
    )
    return AggregateMetrics(
        total=total,
        passed=passed,
        failed=failed,
        warnings=warnings,
        success_rate=success_rate,
        recovery_success_rate=recovery_success_rate,
        average_retries=average_retries,
        average_latency_ms=average_latency_ms,
        partial_completion_rate=partial_completion_rate,
        fallback_frequency=fallback_frequency,
        tool_failure_distribution=tool_failure_distribution,
    )
