from __future__ import annotations

from rich.columns import Columns
from rich.panel import Panel
from rich.progress_bar import ProgressBar
from rich.table import Table
from rich.text import Text

from app.ui.metrics import (
    GlobalSummary,
    MerchantView,
    RecoveryEvent,
    TimelineEntry,
    ToolMetrics,
)
from app.ui.renderers import (
    render_confidence,
    render_decision,
    render_phase,
    render_status,
)


def build_global_panel(summary: GlobalSummary) -> Panel:
    table = Table.grid(expand=True)
    table.add_column(justify="left")
    table.add_column(justify="right")

    table.add_row("Active merchants", str(summary.active_merchants))
    table.add_row(
        "Completed merchants", f"[green]{summary.completed_merchants}[/green]"
    )
    table.add_row("Failed merchants", f"[red]{summary.failed_merchants}[/red]")
    table.add_row("Current phase", render_phase(summary.current_phase))
    table.add_row("Total runtime", f"{summary.total_runtime_s:.2f}s")
    table.add_row("Tool calls", str(summary.tool_calls))
    table.add_row("Retry count", str(summary.retry_count))
    table.add_row("Fallback count", str(summary.fallback_count))
    table.add_row("Token estimate", str(summary.token_estimate))
    table.add_row("Estimated cost", f"${summary.estimated_cost_usd:.4f}")
    table.add_row("Throughput", f"{summary.merchant_throughput_per_min:.2f}/min")
    table.add_row("Partial completion", f"{summary.partial_completion_pct:.1f}%")
    table.add_row("Avg retries", f"{summary.avg_retries_per_merchant:.3f}")

    halt_reasons = (
        ", ".join(
            f"{reason}:{count}"
            for reason, count in sorted(summary.halt_reasons.items())
        )
        or "-"
    )
    table.add_row(
        "Halt reasons",
        Text(
            halt_reasons[:80] + ("..." if len(halt_reasons) > 80 else ""), style="dim"
        ),
    )

    budget_table = Table.grid(expand=True)
    budget_table.add_column()
    budget_table.add_column(width=30)
    budget_table.add_column(justify="right")

    call_pct = _ratio_pct(
        summary.budget_tool_calls_used, summary.budget_tool_calls_limit
    )
    token_pct = _ratio_pct(summary.budget_tokens_used, summary.budget_tokens_limit)

    budget_table.add_row(
        "Tool-call budget",
        ProgressBar(total=100, completed=call_pct),
        f"{summary.budget_tool_calls_used}/{max(summary.budget_tool_calls_limit, 1)}",
    )
    budget_table.add_row(
        "Token budget",
        ProgressBar(total=100, completed=token_pct),
        f"{summary.budget_tokens_used}/{max(summary.budget_tokens_limit, 1)}",
    )

    return Panel(
        Columns([table, budget_table], equal=True),
        title="Global System State",
        border_style="cyan",
    )


def build_timeline_panel(entries: list[TimelineEntry]) -> Panel:
    table = Table(expand=True)
    table.add_column("Time", width=8)
    table.add_column("Merchant", overflow="fold")
    table.add_column("Phase", width=8)
    table.add_column("Tool", overflow="fold")
    table.add_column("Latency", width=8, justify="right")
    table.add_column("Result", width=8)
    table.add_column("Decision", width=10)
    table.add_column("Tokens", width=8, justify="right")

    if not entries:
        table.add_row("-", "-", "-", "-", "0ms", "-", "-", "0")

    for item in entries:
        table.add_row(
            item.timestamp.strftime("%H:%M:%S"),
            item.merchant,
            render_phase(item.phase),
            item.tool_name,
            f"{item.latency_ms}ms",
            render_status(item.success),
            render_decision(item.decision),
            str(item.token_estimate),
        )

    return Panel(table, title="Live Loop Timeline", border_style="magenta")


def build_merchant_panel(rows: list[MerchantView]) -> Panel:
    table = Table(expand=True)
    table.add_column("Merchant", overflow="fold")
    table.add_column("Phase", width=8)
    table.add_column("Tool", overflow="fold")
    table.add_column("Class", width=14)
    table.add_column("Retries", justify="right", width=7)
    table.add_column("Fallbacks", width=18, overflow="fold")
    table.add_column("Conf", justify="right", width=6)
    table.add_column("Status", width=10)

    if not rows:
        table.add_row("-", "-", "-", "-", "0", "-", "0.00", "IDLE")

    for row in rows:
        status_text = "RUNNING"
        status_style = "blue"
        if row.completed and not row.failed:
            status_text = "DONE"
            status_style = "green"
        if row.failed:
            status_text = "FAILED"
            status_style = "red"
        table.add_row(
            row.merchant_name,
            render_phase(row.current_phase),
            row.current_tool,
            row.classification,
            str(row.retries),
            " -> ".join(row.fallback_history) if row.fallback_history else "-",
            render_confidence(row.confidence),
            Text(status_text, style=status_style),
        )

    return Panel(table, title="Merchant Status", border_style="green")


def build_tool_metrics_panel(rows: list[ToolMetrics]) -> Panel:
    table = Table(expand=True)
    table.add_column("Tool", overflow="fold")
    table.add_column("Success", justify="right")
    table.add_column("Failure", justify="right")
    table.add_column("Avg Latency", justify="right")
    table.add_column("Retry Freq", justify="right")
    table.add_column("Timeouts", justify="right")

    if not rows:
        table.add_row("-", "0", "0", "0.00ms", "0.000", "0")

    for row in rows:
        table.add_row(
            row.tool_name,
            f"[green]{row.success_count}[/green]",
            f"[red]{row.failure_count}[/red]",
            f"{row.avg_latency_ms:.2f}ms",
            f"{row.retry_frequency:.3f}",
            str(row.timeout_count),
        )

    return Panel(table, title="Tool Metrics", border_style="yellow")


def build_recovery_panel(events: list[RecoveryEvent]) -> Panel:
    table = Table(expand=True)
    table.add_column("Time", width=8)
    table.add_column("Merchant", overflow="fold")
    table.add_column("Kind", width=14)
    table.add_column("Details", overflow="fold")

    if not events:
        table.add_row("-", "-", "-", "No recovery events yet")

    for item in events:
        style = "white"
        if item.kind == "RETRY":
            style = "yellow"
        elif item.kind == "REPLAN":
            style = "magenta"
        elif item.kind == "FALLBACK":
            style = "cyan"
        elif item.kind == "DEGRADE":
            style = "orange3"
        elif item.kind == "BUDGET_HALT":
            style = "bold red"

        table.add_row(
            item.timestamp.strftime("%H:%M:%S"),
            item.merchant,
            Text(item.kind, style=style),
            item.details,
        )

    return Panel(table, title="Recovery Events", border_style="red")


def _ratio_pct(used: int, limit: int) -> float:
    if limit <= 0:
        return 0.0
    return min(100.0, max(0.0, (used / limit) * 100.0))
