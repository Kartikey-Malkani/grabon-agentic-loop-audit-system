from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable

from app.data.merchants import MERCHANT_FIXTURES, MerchantDealFixture
from app.data.mock_db import MockMerchantDealStore
from app.models.state import Action, AgentState, BudgetLimits
from app.orchestrator.planner import ActionPlanner


@dataclass(slots=True)
class ScenarioRunConfig:
    seed: int
    merchants: list[tuple[str, str]]
    store: MockMerchantDealStore
    budget: BudgetLimits | None = None
    planner_factory: Callable[[], ActionPlanner] = ActionPlanner
    notes: str = ""
    expected_outcome: str = ""
    max_runtime_seconds: float | None = None


@dataclass(slots=True)
class EvalScenario:
    scenario_id: str
    category: str
    description: str
    runner: Callable[[], ScenarioRunConfig]
    expected: dict[str, Any] = field(default_factory=dict)


class ScenarioAwarePlanner(ActionPlanner):
    def __init__(self, scenario_id: str, failure_mode: str | None = None) -> None:
        super().__init__()
        self.scenario_id = scenario_id
        self.failure_mode = failure_mode

    def next_action(self, state: AgentState) -> Action:
        action = super().next_action(state)
        retry_count = state.retry_counts.get(action.tool_name, 0)
        if (
            self.failure_mode == "timeout"
            and action.tool_name == "fetch_html_tool"
            and retry_count == 0
        ):
            action.arguments["simulate_latency_ms"] = 2500
            action.arguments["timeout_seconds"] = 0.05
            action.arguments["force_timeout"] = True
        if (
            self.failure_mode == "rate_limit"
            and action.tool_name == "fetch_html_tool"
            and retry_count == 0
        ):
            action.arguments["force_rate_limit"] = True
        return action


def _base_store() -> MockMerchantDealStore:
    return MockMerchantDealStore(
        {key: fixture for key, fixture in MERCHANT_FIXTURES.items()}
    )


def _scenario_store(fixtures: dict[str, MerchantDealFixture]) -> MockMerchantDealStore:
    base = {key: fixture for key, fixture in MERCHANT_FIXTURES.items()}
    base.update(fixtures)
    return MockMerchantDealStore(base)


def _make_fallback_fixture() -> MerchantDealFixture:
    return MerchantDealFixture(
        merchant_id="fallback-shop",
        merchant_name="Fallback Shop",
        url="https://example.com/fallback-shop",
        origin_html="",
        cached_html="",
        rendered_html="""<html><body><section><article>Flat 60% off on demo items - Code FALL60 - Valid till 31 May 2026</article></section></body></html>""",
        canonical_deals=[
            {
                "deal_id": "fallback-1",
                "headline": "Flat 60% off on demo items",
                "discount": "60%",
                "coupon_code": "FALL60",
                "expiry": date(2026, 5, 31),
                "conditions": "Demo only",
                "deal_type": "coupon",
                "status": "Fresh",
            }
        ],
    )


def _make_empty_fixture() -> MerchantDealFixture:
    return MerchantDealFixture(
        merchant_id="empty-merchant",
        merchant_name="Empty Merchant",
        url="https://example.com/empty",
        origin_html="",
        cached_html="",
        rendered_html="",
        canonical_deals=[],
    )


def _make_broken_schema_fixture() -> MerchantDealFixture:
    return MerchantDealFixture(
        merchant_id="broken-schema",
        merchant_name="Broken Schema",
        url="https://example.com/broken-schema",
        origin_html="<html><body><div class='deal'><span>Malformed deal SAVE50</span></div></body></html>",
        cached_html="<html><body><div class='cache'>Malformed cache</div></body></html>",
        rendered_html="<html><body><section><article>Malformed render only</article></section></body></html>",
        canonical_deals=[
            {
                "deal_id": "broken-1",
                "headline": "Malformed render only",
                "discount": None,
                "coupon_code": "SAVE50",
                "expiry": None,
                "conditions": None,
                "deal_type": "coupon",
                "status": "Stale",
            }
        ],
    )


def _make_invalid_fixture() -> MerchantDealFixture:
    return MerchantDealFixture(
        merchant_id="invalid-merchant",
        merchant_name="Invalid Merchant",
        url="https://example.com/invalid",
        origin_html="",
        cached_html="",
        rendered_html="",
        canonical_deals=[],
    )


def _make_timeout_fixture() -> MerchantDealFixture:
    return MerchantDealFixture(
        merchant_id="timeout-merchant",
        merchant_name="Timeout Merchant",
        url="https://example.com/timeout",
        origin_html="<html><body><section><div class='deal-card'><span class='headline'>Slow deal</span></div></section></body></html>",
        cached_html="",
        rendered_html="<html><body><section><article>Slow deal - Code SLOW10</article></section></body></html>",
        canonical_deals=[
            {
                "deal_id": "timeout-1",
                "headline": "Slow deal",
                "discount": None,
                "coupon_code": "SLOW10",
                "expiry": None,
                "conditions": "Demo",
                "deal_type": "coupon",
                "status": "Fresh",
            }
        ],
    )


def _make_429_fixture() -> MerchantDealFixture:
    return MerchantDealFixture(
        merchant_id="rate-limit-merchant",
        merchant_name="Rate Limit Merchant",
        url="https://example.com/rate-limit",
        origin_html="<html><body><section><div class='deal-card'><span class='headline'>Limited deal</span></div></section></body></html>",
        cached_html="<html><body><div class='cache'>Limited deal - code LIMIT10</div></body></html>",
        rendered_html="<html><body><section><article>Limited deal - code LIMIT10</article></section></body></html>",
        canonical_deals=[
            {
                "deal_id": "rate-limit-1",
                "headline": "Limited deal",
                "discount": None,
                "coupon_code": "LIMIT10",
                "expiry": None,
                "conditions": None,
                "deal_type": "coupon",
                "status": "Fresh",
            }
        ],
    )


def _make_parse_failure_fixture() -> MerchantDealFixture:
    return MerchantDealFixture(
        merchant_id="parse-failure",
        merchant_name="Parse Failure Merchant",
        url="https://example.com/parse-failure",
        origin_html="<html><body></body></html>",
        cached_html="",
        rendered_html="<html><body><section><article>Recovered only after replan</article></section></body></html>",
        canonical_deals=[],
    )


def all_scenarios() -> list[EvalScenario]:
    return [
        EvalScenario(
            scenario_id="happy-normal-success",
            category="happy_path",
            description="Normal merchant audit success for Amazon.",
            runner=lambda: ScenarioRunConfig(
                seed=11,
                merchants=[("amazon", "Amazon")],
                store=_base_store(),
                expected_outcome="success",
            ),
            expected={"halt_reason_contains": "compare_db_tool"},
        ),
        EvalScenario(
            scenario_id="happy-batch-success",
            category="happy_path",
            description="Multi-merchant batch success across the catalog.",
            runner=lambda: ScenarioRunConfig(
                seed=12,
                merchants=[
                    ("myntra", "Myntra"),
                    ("zomato", "Zomato"),
                    ("flipkart", "Flipkart"),
                ],
                store=_base_store(),
                expected_outcome="batch_success",
            ),
            expected={"all_halted": True},
        ),
        EvalScenario(
            scenario_id="happy-fallback-recovery",
            category="happy_path",
            description="Successful fallback recovery when origin and cache fail but rendering works.",
            runner=lambda: ScenarioRunConfig(
                seed=13,
                merchants=[("fallback-shop", "Fallback Shop")],
                store=_scenario_store({"fallback-shop": _make_fallback_fixture()}),
                expected_outcome="fallback_success",
            ),
            expected={"uses_fallback": True},
        ),
        EvalScenario(
            scenario_id="happy-stale-detection",
            category="happy_path",
            description="Detect stale deals on Amazon and Flipkart-style content.",
            runner=lambda: ScenarioRunConfig(
                seed=14,
                merchants=[("amazon", "Amazon")],
                store=_base_store(),
                expected_outcome="stale_detected",
            ),
            expected={"classification_contains": "Stale"},
        ),
        EvalScenario(
            scenario_id="happy-updated-detection",
            category="happy_path",
            description="Detect updated deals after comparison against the mock DB.",
            runner=lambda: ScenarioRunConfig(
                seed=15,
                merchants=[("flipkart", "Flipkart")],
                store=_base_store(),
                expected_outcome="updated_detected",
            ),
            expected={"classification_contains": "Updated"},
        ),
        EvalScenario(
            scenario_id="recovery-transient-timeout",
            category="failure_recovery",
            description="Transient timeout recovery using the real tool retry and backoff flow.",
            runner=lambda: ScenarioRunConfig(
                seed=16,
                merchants=[("timeout-merchant", "Timeout Merchant")],
                store=_scenario_store({"timeout-merchant": _make_timeout_fixture()}),
                planner_factory=lambda: ScenarioAwarePlanner(
                    "recovery-transient-timeout", failure_mode="timeout"
                ),
                expected_outcome="transient_recovery",
            ),
            expected={"failure_kind": "TRANSIENT"},
        ),
        EvalScenario(
            scenario_id="recovery-429-backoff",
            category="failure_recovery",
            description="429 retry and backoff handling on a seeded rate-limit scenario.",
            runner=lambda: ScenarioRunConfig(
                seed=17,
                merchants=[("rate-limit-merchant", "Rate Limit Merchant")],
                store=_scenario_store({"rate-limit-merchant": _make_429_fixture()}),
                planner_factory=lambda: ScenarioAwarePlanner(
                    "recovery-429-backoff", failure_mode="rate_limit"
                ),
                expected_outcome="rate_limit_retry",
            ),
            expected={"failure_kind": "TRANSIENT"},
        ),
        EvalScenario(
            scenario_id="recovery-parse-replan",
            category="failure_recovery",
            description="HTML parsing failure leading to replan behavior.",
            runner=lambda: ScenarioRunConfig(
                seed=18,
                merchants=[("parse-failure", "Parse Failure Merchant")],
                store=_scenario_store({"parse-failure": _make_parse_failure_fixture()}),
                expected_outcome="replan",
            ),
            expected={"failure_kind": "PERSISTENT"},
        ),
        EvalScenario(
            scenario_id="budget-max-tool-calls",
            category="budget",
            description="Halt when max tool calls are exceeded.",
            runner=lambda: ScenarioRunConfig(
                seed=19,
                merchants=[("amazon", "Amazon")],
                store=_base_store(),
                budget=BudgetLimits(
                    max_tool_calls=1,
                    max_iterations=10,
                    max_failures=5,
                    max_runtime_seconds=30,
                ),
                expected_outcome="budget_halt",
            ),
            expected={"halt_reason_contains": "tool-call budget"},
        ),
        EvalScenario(
            scenario_id="budget-max-runtime",
            category="budget",
            description="Halt when runtime budget is exceeded.",
            runner=lambda: ScenarioRunConfig(
                seed=20,
                merchants=[("amazon", "Amazon")],
                store=_base_store(),
                budget=BudgetLimits(
                    max_tool_calls=25,
                    max_iterations=50,
                    max_failures=5,
                    max_runtime_seconds=0.0001,
                ),
                expected_outcome="budget_halt",
            ),
            expected={"halt_reason_contains": "runtime budget"},
        ),
        EvalScenario(
            scenario_id="impossible-invalid-merchant",
            category="impossible",
            description="Completely invalid merchant fixture.",
            runner=lambda: ScenarioRunConfig(
                seed=21,
                merchants=[("invalid-merchant", "Invalid Merchant")],
                store=_base_store(),
                budget=BudgetLimits(
                    max_tool_calls=2,
                    max_iterations=2,
                    max_failures=2,
                    max_runtime_seconds=10,
                ),
                expected_outcome="invalid_merchant",
            ),
            expected={"halt_reason_contains": "fatal failure on fetch_html_tool"},
        ),
        EvalScenario(
            scenario_id="impossible-empty-content",
            category="impossible",
            description="Empty merchant content that can only degrade partially.",
            runner=lambda: ScenarioRunConfig(
                seed=22,
                merchants=[("empty-merchant", "Empty Merchant")],
                store=_scenario_store({"empty-merchant": _make_empty_fixture()}),
                budget=BudgetLimits(
                    max_tool_calls=3,
                    max_iterations=4,
                    max_failures=3,
                    max_runtime_seconds=10,
                ),
                expected_outcome="empty_content",
            ),
            expected={"partial_report": True},
        ),
        EvalScenario(
            scenario_id="impossible-broken-schema",
            category="impossible",
            description="Merchant with broken schema that forces schema recovery.",
            runner=lambda: ScenarioRunConfig(
                seed=23,
                merchants=[("broken-schema", "Broken Schema")],
                store=_scenario_store({"broken-schema": _make_broken_schema_fixture()}),
                budget=BudgetLimits(
                    max_tool_calls=6,
                    max_iterations=8,
                    max_failures=4,
                    max_runtime_seconds=10,
                ),
                expected_outcome="broken_schema",
            ),
            expected={"classification_contains": "Stale"},
        ),
    ]
