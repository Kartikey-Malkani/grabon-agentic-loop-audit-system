from __future__ import annotations

import asyncio
from contextlib import AbstractContextManager
from threading import Lock
from typing import Any

from rich.console import Console, Group, RenderableType
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel

from app.config import Settings
from app.evals.runner import EvalRunner
from app.models.state import AgentState
from app.orchestrator.engine import AgentOrchestrator
from app.orchestrator.loop import LoopEvent
from app.tools.registry import ToolRegistry
from app.ui.metrics import ObservabilityStore
from app.ui.panels import (
    build_global_panel,
    build_merchant_panel,
    build_recovery_panel,
    build_timeline_panel,
    build_tool_metrics_panel,
)


class TerminalDashboard(AbstractContextManager["TerminalDashboard"]):
    """Rich Live terminal dashboard for real-time loop observability."""

    def __init__(
        self,
        *,
        console: Console | None = None,
        refresh_per_second: int = 8,
        max_timeline: int = 300,
    ) -> None:
        self.console = console or Console()
        self.store = ObservabilityStore(max_timeline=max_timeline)
        self.refresh_per_second = refresh_per_second
        self._live: Live | None = None
        self._lock = Lock()

    def start(self) -> None:
        if self._live is not None:
            return
        self._live = Live(
            self.render(),
            console=self.console,
            refresh_per_second=self.refresh_per_second,
            screen=False,
            transient=False,
        )
        self._live.start()

    def stop(self) -> None:
        if self._live is None:
            return
        self._live.stop()
        self._live = None

    def __enter__(self) -> "TerminalDashboard":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()

    def on_loop_event(self, event: LoopEvent, state: AgentState) -> None:
        with self._lock:
            self.store.ingest(event, state)
            if self._live is not None:
                self._live.update(self.render(), refresh=True)

    def render(self) -> RenderableType:
        summary = self.store.summary()
        layout = Layout()
        layout.split_column(
            Layout(name="top", ratio=3),
            Layout(name="mid", ratio=4),
            Layout(name="bottom", ratio=3),
        )
        layout["top"].split_row(
            Layout(build_global_panel(summary), ratio=2),
            Layout(build_recovery_panel(self.store.latest_recovery_events()), ratio=3),
        )
        layout["mid"].split_row(
            Layout(build_timeline_panel(self.store.latest_timeline()), ratio=3),
            Layout(build_merchant_panel(self.store.merchant_rows()), ratio=2),
        )
        layout["bottom"].update(build_tool_metrics_panel(self.store.tool_rows()))
        return Group(
            layout,
            Panel(
                "Live event stream from loop/tool/recovery telemetry",
                border_style="bright_black",
            ),
        )


async def run_live_batch(
    merchants: list[tuple[str, str]],
    *,
    settings: Settings | None = None,
    registry: ToolRegistry | None = None,
) -> list[AgentState]:
    config = settings or Settings()
    with TerminalDashboard() as dashboard:
        orchestrator = AgentOrchestrator(
            settings=config,
            registry=registry or ToolRegistry(),
            event_listeners=[dashboard.on_loop_event],
        )
        return await orchestrator.run_batch(merchants)


async def run_live_eval(*, output_dir: str = "eval_results") -> dict[str, Any]:
    with TerminalDashboard() as dashboard:
        runner = EvalRunner(event_listeners=[dashboard.on_loop_event])
        result = await runner.run_all()
        dashboard.console.print(f"Eval reports written to {output_dir}")
        return result


def main() -> None:
    merchants = [
        ("amazon", "Amazon"),
        ("myntra", "Myntra"),
        ("unknown-merchant", "Unknown Merchant"),
    ]
    asyncio.run(run_live_batch(merchants))


if __name__ == "__main__":
    main()
