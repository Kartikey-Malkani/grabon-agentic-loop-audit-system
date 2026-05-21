from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from app.config import Settings
from app.models.state import AgentState
from app.orchestrator.loop import AgentLoop
from app.orchestrator.planner import ActionPlanner
from app.orchestrator.policies import DecisionPolicy, TransitionGuard
from app.orchestrator.recovery import RecoveryManager
from app.tools.bootstrap import register_default_tools
from app.tools.registry import ToolRegistry

if TYPE_CHECKING:
    from app.orchestrator.loop import LoopEventListener


@dataclass
class OrchestratorSnapshot:
    phase: str
    merchant_name: str
    tool_calls: int
    failures: int
    token_estimate: int
    halt_reason: str | None = None


@dataclass
class AgentOrchestrator:
    """Coordinates the explicit PLAN -> ACT -> OBSERVE -> DECIDE loop."""

    settings: Settings
    registry: ToolRegistry = field(default_factory=ToolRegistry)
    planner: ActionPlanner = field(default_factory=ActionPlanner)
    policy: DecisionPolicy = field(default_factory=DecisionPolicy)
    recovery: RecoveryManager = field(default_factory=RecoveryManager)
    guard: TransitionGuard = field(default_factory=TransitionGuard)
    event_listeners: list["LoopEventListener"] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.registry.list_tools():
            register_default_tools(self.registry)
        self.loop = AgentLoop(
            settings=self.settings,
            registry=self.registry,
            planner=self.planner,
            policy=self.policy,
            recovery=self.recovery,
            guard=self.guard,
            event_listeners=list(self.event_listeners),
        )

    def describe(self) -> str:
        return (
            f"{self.settings.app_name} running with provider={self.settings.default_provider} "
            f"and models(openai={self.settings.openai_model}, gemini={self.settings.gemini_model}, "
            f"ollama={self.settings.ollama_model})"
        )

    def create_state(self, merchant_id: str, merchant_name: str) -> AgentState:
        return AgentState(merchant_id=merchant_id, merchant_name=merchant_name)

    def snapshot(self, state: AgentState) -> OrchestratorSnapshot:
        return OrchestratorSnapshot(
            phase=state.current_phase.value,
            merchant_name=state.merchant_name,
            tool_calls=len(state.tool_history),
            failures=state.failure_count,
            token_estimate=state.token_estimate,
            halt_reason=state.halt_reason,
        )

    async def run_merchant(self, merchant_id: str, merchant_name: str) -> AgentState:
        state = self.create_state(merchant_id=merchant_id, merchant_name=merchant_name)
        return await self.loop.run_merchant(state)

    async def run_batch(self, merchants: list[tuple[str, str]]) -> list[AgentState]:
        return await self.loop.run_batch(merchants)
