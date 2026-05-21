from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.config import Settings
from app.evals.reporting import write_reports
from app.evals.scenarios import EvalScenario, ScenarioRunConfig, all_scenarios
from app.evals.scoring import AggregateMetrics, ScenarioScore, aggregate, score_scenario
from app.orchestrator.engine import AgentOrchestrator
from app.tools.bootstrap import register_default_tools
from app.tools.registry import ToolRegistry

if TYPE_CHECKING:
    from app.models.state import AgentState
    from app.orchestrator.loop import LoopEvent


class EvalRunner:
    def __init__(
        self,
        output_dir: Path | None = None,
        logger: logging.Logger | None = None,
        event_listeners: (
            list[Callable[["LoopEvent", "AgentState"], None]] | None
        ) = None,
    ) -> None:
        self.output_dir = output_dir or Path("eval_results")
        self.logger = logger or logging.getLogger("grabon.agent.eval")
        self.event_listeners = event_listeners or []

    async def run_scenario(
        self, scenario: EvalScenario
    ) -> tuple[ScenarioScore, dict[str, Any], Any]:
        config = scenario.runner()
        random.seed(config.seed)
        registry = ToolRegistry()
        register_default_tools(registry, config.store)
        orchestrator = AgentOrchestrator(
            Settings(), registry=registry, event_listeners=list(self.event_listeners)
        )
        if config.planner_factory is not None:
            orchestrator.planner = config.planner_factory()
            orchestrator.loop.planner = orchestrator.planner

        states = []
        for merchant_id, merchant_name in config.merchants:
            state = orchestrator.create_state(merchant_id, merchant_name)
            if config.budget is not None:
                state.budget = config.budget
            states.append(await orchestrator.loop.run_merchant(state))

        score = score_scenario(
            scenario.scenario_id,
            states if len(states) > 1 else states[0],
            scenario.expected,
        )
        trace = self._build_trace(scenario, config, states)
        return score, trace, states if len(states) > 1 else states[0]

    async def run_all(self) -> dict[str, Any]:
        scenarios = all_scenarios()
        scores: list[ScenarioScore] = []
        traces: dict[str, Any] = {}
        states_by_scenario: dict[str, Any] = {}

        for scenario in scenarios:
            score, trace, states = await self.run_scenario(scenario)
            scores.append(score)
            traces[scenario.scenario_id] = trace
            states_by_scenario[scenario.scenario_id] = states

        aggregate_metrics = aggregate(scores, states_by_scenario)
        report_paths = write_reports(self.output_dir, scores, aggregate_metrics, traces)
        return {
            "scores": scores,
            "aggregate_metrics": aggregate_metrics,
            "traces": traces,
            "report_paths": report_paths,
            "states_by_scenario": states_by_scenario,
        }

    def _build_trace(
        self, scenario: EvalScenario, config: ScenarioRunConfig, states: list[Any]
    ) -> dict[str, Any]:
        return {
            "scenario_id": scenario.scenario_id,
            "category": scenario.category,
            "description": scenario.description,
            "seed": config.seed,
            "merchants": config.merchants,
            "notes": config.notes,
            "states": [state.model_dump(mode="python") for state in states],
        }


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    runner = EvalRunner()
    result = asyncio.run(runner.run_all())
    aggregate_metrics: AggregateMetrics = result["aggregate_metrics"]
    scores: list[ScenarioScore] = result["scores"]

    print(
        f"PASS: {aggregate_metrics.passed} | FAIL: {aggregate_metrics.failed} | WARNING: {aggregate_metrics.warnings}"
    )
    print(f"Success rate: {aggregate_metrics.success_rate:.3f}")
    print(f"Recovery success rate: {aggregate_metrics.recovery_success_rate:.3f}")
    print(f"Average retries: {aggregate_metrics.average_retries:.3f}")
    print(f"Average latency ms: {aggregate_metrics.average_latency_ms:.2f}")
    print(f"Fallback frequency: {aggregate_metrics.fallback_frequency:.3f}")
    print(f"Partial completion rate: {aggregate_metrics.partial_completion_rate:.3f}")
    print("Scenario results:")
    for score in scores:
        print(f"- {score.scenario_id}: {score.status}")


if __name__ == "__main__":
    main()
