from __future__ import annotations

from rich.text import Text


def render_status(success: bool | None) -> Text:
    if success is None:
        return Text("-", style="dim")
    if success:
        return Text("SUCCESS", style="bold green")
    return Text("FAIL", style="bold red")


def render_phase(phase: str) -> Text:
    palette = {
        "PLAN": "cyan",
        "ACT": "blue",
        "OBSERVE": "magenta",
        "DECIDE": "yellow",
        "HALT": "green",
        "ERROR": "bold red",
    }
    return Text(phase, style=palette.get(phase, "white"))


def render_decision(decision: str | None) -> Text:
    if not decision:
        return Text("-", style="dim")
    palette = {
        "CONTINUE": "green",
        "RETRY": "yellow",
        "REPLAN": "magenta",
        "FALLBACK": "bright_cyan",
        "DEGRADE": "orange3",
        "HALT": "red",
    }
    return Text(decision, style=palette.get(decision, "white"))


def render_percent(value: float) -> Text:
    if value >= 90:
        style = "bold green"
    elif value >= 60:
        style = "yellow"
    else:
        style = "red"
    return Text(f"{value:.1f}%", style=style)


def render_confidence(value: float) -> Text:
    if value >= 0.85:
        return Text(f"{value:.2f}", style="bold green")
    if value >= 0.6:
        return Text(f"{value:.2f}", style="yellow")
    return Text(f"{value:.2f}", style="red")
