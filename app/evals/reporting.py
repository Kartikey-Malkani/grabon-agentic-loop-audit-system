from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from app.evals.scoring import AggregateMetrics, ScenarioScore


def write_reports(
    output_dir: Path,
    scores: list[ScenarioScore],
    aggregate_metrics: AggregateMetrics,
    traces: dict[str, Any],
) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    trace_dir = output_dir / "traces"
    trace_dir.mkdir(parents=True, exist_ok=True)

    for scenario_id, trace in traces.items():
        (trace_dir / f"{scenario_id}.json").write_text(
            json.dumps(trace, default=str, indent=2), encoding="utf-8"
        )

    payload = {
        "aggregate_metrics": asdict(aggregate_metrics),
        "scenarios": [
            {
                "scenario_id": score.scenario_id,
                "status": score.status,
                "messages": score.messages,
                "metrics": score.metrics,
            }
            for score in scores
        ],
    }
    latest = output_dir / "latest.json"
    latest.write_text(json.dumps(payload, default=str, indent=2), encoding="utf-8")

    summary = output_dir / "summary.txt"
    summary_lines = [
        f"Total scenarios: {aggregate_metrics.total}",
        f"PASS: {aggregate_metrics.passed}",
        f"FAIL: {aggregate_metrics.failed}",
        f"WARNING: {aggregate_metrics.warnings}",
        f"Success rate: {aggregate_metrics.success_rate:.3f}",
        f"Recovery success rate: {aggregate_metrics.recovery_success_rate:.3f}",
        f"Average retries: {aggregate_metrics.average_retries:.3f}",
        f"Average latency ms: {aggregate_metrics.average_latency_ms:.2f}",
        f"Fallback frequency: {aggregate_metrics.fallback_frequency:.3f}",
        f"Partial completion rate: {aggregate_metrics.partial_completion_rate:.3f}",
    ]
    summary.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    return {"latest": latest, "summary": summary, "trace_dir": trace_dir}
