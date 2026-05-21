from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class AgentPhase(str, Enum):
    PLAN = "PLAN"
    ACT = "ACT"
    OBSERVE = "OBSERVE"
    DECIDE = "DECIDE"
    HALT = "HALT"
    ERROR = "ERROR"


class FailureKind(str, Enum):
    TRANSIENT = "TRANSIENT"
    PERSISTENT = "PERSISTENT"
    FATAL = "FATAL"


class DecisionKind(str, Enum):
    CONTINUE = "CONTINUE"
    RETRY = "RETRY"
    REPLAN = "REPLAN"
    FALLBACK = "FALLBACK"
    DEGRADE = "DEGRADE"
    HALT = "HALT"


class BudgetLimits(BaseModel):
    max_tokens: int = 25_000
    max_tool_calls: int = 25
    max_runtime_seconds: float = 180.0
    max_failures: int = 5
    max_iterations: int = 50


class RetryPolicy(BaseModel):
    max_attempts: int = 3
    initial_backoff_seconds: float = 0.5
    max_backoff_seconds: float = 8.0
    jitter_ratio: float = 0.2
    retry_on: tuple[FailureKind, ...] = (FailureKind.TRANSIENT,)


class Action(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: float = 30.0
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)
    expected_output: str = "structured result"


class StepRecord(BaseModel):
    step_index: int
    phase: AgentPhase
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: datetime | None = None
    latency_ms: int | None = None
    token_estimate: int = 0
    decision: DecisionKind | None = None
    action: Action | None = None
    note: str | None = None


class BudgetUsage(BaseModel):
    token_estimate: int = 0
    tool_calls: int = 0
    failures: int = 0
    iterations: int = 0
    runtime_seconds: float = 0.0


class ToolObservation(BaseModel):
    tool_name: str
    success: bool
    latency_ms: int = 0
    token_estimate: int = 0
    confidence: float = 0.0
    output_summary: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)
    retry_count: int = 0
    failure_kind: FailureKind | None = None
    recovery_signal: str | None = None


class ToolCallRecord(BaseModel):
    tool_name: str
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: datetime | None = None
    success: bool = False
    latency_ms: int | None = None
    attempt: int = 1
    error: str | None = None
    input_payload: dict[str, Any] = Field(default_factory=dict)
    output_payload: dict[str, Any] | None = None


class LoopDecision(BaseModel):
    decision: DecisionKind
    next_phase: AgentPhase
    rationale: str
    should_replan: bool = False
    should_retry: bool = False
    should_stop: bool = False
    fallback_tool: str | None = None


class AgentState(BaseModel):
    run_id: UUID = Field(default_factory=uuid4)
    merchant_id: str
    merchant_name: str
    current_phase: AgentPhase = AgentPhase.PLAN
    current_action: Action | None = None
    objective: str = "Audit merchant deal pages and classify deal state"
    plan: list[str] = Field(default_factory=list)
    observations: list[str] = Field(default_factory=list)
    completed_actions: list[str] = Field(default_factory=list)
    failed_tools: list[str] = Field(default_factory=list)
    retry_counts: dict[str, int] = Field(default_factory=dict)
    fallback_history: list[str] = Field(default_factory=list)
    reasoning_trace: list[str] = Field(default_factory=list)
    decisions: list[LoopDecision] = Field(default_factory=list)
    tool_history: list[ToolCallRecord] = Field(default_factory=list)
    tool_outputs: dict[str, dict[str, Any]] = Field(default_factory=dict)
    step_history: list[StepRecord] = Field(default_factory=list)
    failure_count: int = 0
    budget_usage: BudgetUsage = Field(default_factory=BudgetUsage)
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    budget: BudgetLimits = Field(default_factory=BudgetLimits)
    finished: bool = False
    halted: bool = False
    halt_reason: str | None = None
    final_summary: dict[str, Any] = Field(default_factory=dict)
    current_merchant: str | None = None
    partial_report: dict[str, Any] = Field(default_factory=dict)
    extracted_deals: list[dict[str, Any]] = Field(default_factory=list)
    merchant_classifications: dict[str, Any] = Field(default_factory=dict)
    merchant_results: list[dict[str, Any]] = Field(default_factory=list)
    confidence_scores: dict[str, float] = Field(default_factory=dict)
    current_observation: ToolObservation | None = None

    def mark_updated(self) -> None:
        self.last_updated_at = datetime.now(timezone.utc)

    def set_current_merchant(self, merchant_name: str) -> None:
        self.current_merchant = merchant_name
        self.merchant_name = merchant_name
        self.mark_updated()

    @property
    def token_estimate(self) -> int:
        return self.budget_usage.token_estimate

    @token_estimate.setter
    def token_estimate(self, value: int) -> None:
        self.budget_usage.token_estimate = value

    @property
    def phase(self) -> AgentPhase:
        """Compatibility alias for older code that used `phase`.

        Returns the current_phase enum.
        """
        return self.current_phase

    @phase.setter
    def phase(self, value: AgentPhase | str) -> None:
        if isinstance(value, str):
            try:
                self.current_phase = AgentPhase(value)
            except Exception:
                # tolerate string values that are already the enum name
                self.current_phase = AgentPhase[value]
        else:
            self.current_phase = value
