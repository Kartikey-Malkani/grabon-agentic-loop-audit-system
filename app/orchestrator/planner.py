from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from app.models.state import Action, AgentState, RetryPolicy


@dataclass(slots=True)
class PlannerContext:
    merchant_name: str
    failed_tools: set[str] = field(default_factory=set)
    completed_actions: set[str] = field(default_factory=set)


class ActionPlanner:
    """Selects the next action from state while avoiding repeated failed strategies."""

    def __init__(self, action_order: Iterable[str] | None = None) -> None:
        self.action_order = list(
            action_order
            or [
                "fetch_html_tool",
                "parse_html_tool",
                "extract_deals_tool",
                "compare_db_tool",
                "google_cache_tool",
                "js_render_tool",
            ]
        )

    def build_context(self, state: AgentState) -> PlannerContext:
        return PlannerContext(
            merchant_name=state.current_merchant or state.merchant_name,
            failed_tools=set(state.failed_tools),
            completed_actions=set(state.completed_actions),
        )

    def next_action(self, state: AgentState) -> Action:
        context = self.build_context(state)
        candidate = self._select_tool(state, context)
        step_index = len(state.step_history) + 1
        fallback_from = state.fallback_history[-1] if state.fallback_history else None
        arguments = {
            "merchant_id": state.merchant_id,
            "merchant_name": context.merchant_name,
            "step_index": step_index,
            "fallback_from": fallback_from,
            "retry_count": state.retry_counts.get(candidate, 0),
        }
        if candidate in {"fetch_html_tool", "google_cache_tool", "js_render_tool"}:
            arguments["url"] = (
                state.tool_outputs.get("fetch_html_tool", {}).get("final_url")
                or state.tool_outputs.get("google_cache_tool", {}).get("source_url")
                or state.final_summary.get("source_url")
                or f"https://example.com/{state.merchant_id}"
            )
        if candidate == "parse_html_tool":
            arguments["html"] = (
                state.tool_outputs.get("fetch_html_tool", {}).get("html")
                or state.tool_outputs.get("google_cache_tool", {}).get("cached_html")
                or state.tool_outputs.get("js_render_tool", {}).get("rendered_html", "")
            )
        if candidate == "extract_deals_tool":
            arguments["html"] = (
                state.tool_outputs.get("fetch_html_tool", {}).get("html")
                or state.tool_outputs.get("google_cache_tool", {}).get("cached_html")
                or state.tool_outputs.get("js_render_tool", {}).get("rendered_html", "")
            )
            arguments["sections"] = state.tool_outputs.get("parse_html_tool", {}).get(
                "sections", []
            )
            arguments["structured_text"] = state.tool_outputs.get(
                "parse_html_tool", {}
            ).get("structured_text", [])
        if candidate == "compare_db_tool":
            arguments["extracted_deals"] = state.extracted_deals
        if candidate == "flaky_network_tool":
            arguments["endpoint"] = "/health"
            arguments["payload"] = {"merchant": state.merchant_name}
        if candidate == "js_render_tool":
            arguments["html"] = (
                state.tool_outputs.get("fetch_html_tool", {}).get("html")
                or state.tool_outputs.get("google_cache_tool", {}).get("cached_html")
                or state.tool_outputs.get("parse_html_tool", {}).get(
                    "structured_text", [""]
                )[0]
                or ""
            )
        return Action(
            tool_name=candidate,
            arguments=arguments,
            timeout_seconds=30.0,
            retry_policy=RetryPolicy(
                max_attempts=(
                    3 if candidate in {"fetch_html_tool", "js_render_tool"} else 2
                )
            ),
            expected_output=f"{candidate} structured output",
        )

    def replanned_action(self, state: AgentState, failed_tool: str) -> Action:
        context = self.build_context(state)
        context.failed_tools.add(failed_tool)
        candidate = self._select_tool(context)
        return Action(
            tool_name=candidate,
            arguments={
                "merchant_id": state.merchant_id,
                "merchant_name": context.merchant_name,
                "replanned_from": failed_tool,
            },
            timeout_seconds=30.0,
            retry_policy=RetryPolicy(max_attempts=2),
            expected_output=f"fallback output from {candidate}",
        )

    def _select_tool(self, state: AgentState, context: PlannerContext) -> str:
        completed = context.completed_actions
        failed = context.failed_tools
        last = state.current_observation

        if self._pipeline_complete(state):
            return "compare_db_tool"

        if last is None:
            return self._next_pipeline_tool(completed, failed)

        if last.tool_name == "fetch_html_tool" and last.success:
            return (
                "parse_html_tool"
                if "parse_html_tool" not in completed
                else self._next_pipeline_tool(completed, failed)
            )

        if (
            last.tool_name in {"fetch_html_tool", "google_cache_tool", "js_render_tool"}
            and not last.success
        ):
            if last.retry_count == 0 and last.tool_name not in failed:
                return last.tool_name
            if (
                "google_cache_tool" not in completed
                and "google_cache_tool" not in failed
            ):
                return "google_cache_tool"
            if "js_render_tool" not in completed and "js_render_tool" not in failed:
                return "js_render_tool"
            return self._next_pipeline_tool(completed, failed)

        if last.tool_name in {"parse_html_tool", "extract_deals_tool"} and last.success:
            return self._next_pipeline_tool(completed, failed)

        if last.tool_name == "compare_db_tool" and last.success:
            return "compare_db_tool"

        return self._next_pipeline_tool(completed, failed)

    def _next_pipeline_tool(self, completed: set[str], failed: set[str]) -> str:
        pipeline = [
            "fetch_html_tool",
            "parse_html_tool",
            "extract_deals_tool",
            "compare_db_tool",
        ]
        for tool_name in pipeline:
            if tool_name not in completed and tool_name not in failed:
                return tool_name
        if "google_cache_tool" not in completed and "google_cache_tool" not in failed:
            return "google_cache_tool"
        if "js_render_tool" not in completed and "js_render_tool" not in failed:
            return "js_render_tool"
        return "compare_db_tool"

    def _pipeline_complete(self, state: AgentState) -> bool:
        return all(
            tool in state.completed_actions
            for tool in [
                "fetch_html_tool",
                "parse_html_tool",
                "extract_deals_tool",
                "compare_db_tool",
            ]
        )
