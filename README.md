# Autonomous Merchant Audit Agent

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
![Status](https://img.shields.io/badge/Status-Submission%20Ready-success)
![Eval Passing](https://img.shields.io/badge/Eval-13%2F13%20Passing-brightgreen)
![License](https://img.shields.io/badge/License-MIT-yellow)

**Production-style autonomous audit loop, deterministic eval harness, and terminal observability**

---

## 1. Project Overview

This repository contains a production-oriented autonomous agent system designed to audit merchant deal pages and classify deal state (Fresh / Stale / Missing / Updated). It implements:

- A registry-backed tool system that executes network and parsing tasks (no mocked orchestration layer).
- A PLAN → ACT → OBSERVE → DECIDE loop with explicit state management and recovery.
- A deterministic evaluation harness with repeatable failure injection.
- A terminal-based observability dashboard showing live agent behavior and recoveries.

Why this architecture
- Production requirements: deterministic failure injection, reproducible evals, and observable recovery required an explicit loop + registry architecture.
- Separation of concerns: planner, loop, tools, and recovery are decoupled for independent testing and replacement.
- Observability-first: structured events and a terminal dashboard make debugging and auditing straightforward in non-web environments.

---

## 2. System Architecture

Mermaid diagram (high level):

```mermaid
flowchart LR
	subgraph Orchestrator
		Planner --> Loop
		Loop --> DecisionPolicy
		Loop --> RecoveryManager
		Loop --> ToolRegistry
	end
	ToolRegistry --> Tools
	Tools --> External[External Systems: web, cache, DB]
	Loop --> EventBus[Event Bus]
	EventBus --> Observability[Terminal Dashboard]
	EvalRunner --> Loop
	Observability --> Console[Rich Live UI]
```

Key components
- Orchestrator: constructs the `AgentLoop` instance and wires planner, policy, recovery, and the tool registry.
- Planner: `ActionPlanner` selects the next `Action` based on state, observations, and fallback history.
- Loop: `AgentLoop` implements the PLAN → ACT → OBSERVE → DECIDE phases and persists step history in `AgentState`.
- Tool Registry: dynamic registry for `StructuredTool` implementations; tools provide typed input/output schemas.
- Recovery System: failure classifier, backoff strategy, and partial-report generation.
- Observability: `TerminalDashboard` consumes structured `LoopEvent`s and renders panels with `rich`.
- Eval Harness: deterministic `EvalRunner` that runs scenario suites, injects failures, and writes traces and aggregate reports.
- State Management: `AgentState` (Pydantic) holds history, budget, tool-history, decisions, and final summaries.

---

## 3. Agent Loop (PLAN → ACT → OBSERVE → DECIDE)

Overview
- PLAN: Planner proposes an `Action` (tool name + args + retry policy).
- ACT: Loop resolves a `StructuredTool` from `ToolRegistry` and executes it with `ToolContext` (timeout, metadata).
- OBSERVE: Tool outputs are wrapped in `ToolObservation` and appended to `AgentState.observations` and `tool_history`.
- DECIDE: `DecisionPolicy` inspects the observation and state, returning a `LoopDecision` (CONTINUE / RETRY / REPLAN / FALLBACK / DEGRADE / HALT).

Transitions and decisions
- Decisions are encoded as `LoopDecision` objects with `should_retry`, `should_replan`, `fallback_tool`, and `should_stop` flags.
- Retry: triggered for `TRANSIENT` failures or policy-detected transient conditions. Uses `RecoveryManager.sleep_before_retry` with jittered backoff.
- Replan: When parsing detects malformed schema, planner may change next action to an alternate extraction path.
- Fallback: Persistent fetch failures cause policy to use fallback sources (`google_cache_tool`, `js_render_tool`) where available.
- Degrade: When extraction yields no deals, policy can `DEGRADE` to produce a partial report and halt gracefully.
- Budget Enforcement: Each state carries `BudgetLimits` (tokens, tool_calls, runtime, failures, iterations). If budget exhausted, loop halts with a partial report.

Graceful degradation
- If extraction cannot succeed, recovery emits `impossible_merchant` and loop halts with a partial report rather than crashing.

---

## 4. Tool System

All tools inherit from `StructuredTool` and provide typed `input_schema` and `output_schema`.

Implemented tools (registered in `app/tools/bootstrap.py`):
- `FetchHtmlTool`: origin HTTP fetch; supports deterministic `force_rate_limit` and `force_timeout` flags for evals.
- `GoogleCacheTool`: cached copy fetch.
- `JsRenderTool`: simulated JS render engine (accepts `html` either from origin or cache; `html` is optional to support fallback flows).
- `ParseHtmlTool`: HTML parsing using BeautifulSoup; emits `malformed_nodes` metric when schema is noisy.
- `ExtractDealsTool`: extracts structured deals.
- `CompareDbTool`: compares extracted deals to `MockMerchantDealStore` for classification.
- `FlakyNetworkTool`: deterministic flaky network behavior for testing retries.

Schemas
- Defined in `app/tools/schemas.py` (Pydantic models). Schemas carry deterministic eval flags (`force_rate_limit`, `force_timeout`) and additional metadata fields.

Failure taxonomy
- `TransientToolError`: ephemeral (timeouts, 429) -> retries allowed.
- `PersistentToolError`: reproducible (broken schema) -> fallback/replan or degrade.
- `FatalToolError`: unrecoverable (unknown merchant) -> halt with partial report.

Fallback chains
- Fallback mapping is policy-driven. Typical chain: `fetch_html_tool` -> `google_cache_tool` -> `js_render_tool`.
- `parse_html_tool` replan leads to alternative parse/extract paths.

Retry behavior
- Each action carries `RetryPolicy` with `max_attempts`, `initial_backoff_seconds`, `max_backoff_seconds`, and `jitter_ratio`.
- Backoff computed by `BackoffStrategy.delay_for(attempt, policy)` in `app/orchestrator/recovery.py`.

---

## 5. Recovery Engineering

Failure classification
- `FailureClassifier.classify` categorizes errors into TRANSIENT / PERSISTENT / FATAL.
- `RecoveryManager.record_failure` records `ToolCallRecord`, increments `retry_counts`, appends to `reasoning_trace`, and updates `AgentState.failure_count`.

Retry policies
- Default retries are allowed for `TRANSIENT` errors.
- Retries honor exponential backoff with jitter and a max attempts cap.

Backoff strategy
- `BackoffStrategy` uses exponential backoff: delay = initial * 2^(attempt-1) with capped `max_backoff_seconds` and randomized jitter.

Degradation strategy
- On `PERSISTENT` parsing failures, manager instructs planner to replan extraction or to produce a partial report. The loop may `DEGRADE` to halt with partial data.

Impossible merchant handling
- If `extract_deals_tool` produces no deals after reasonable attempts, recovery returns `impossible_merchant`. The agent halts and emits a partial report.

---

## 6. Eval Harness

Overview
- `app/evals/runner.py` orchestrates deterministic scenario runs using a local `ToolRegistry` that can be seeded for reproducibility.
- Scenarios defined in `app/evals/scenarios.py`.
- Deterministic controls: tools accept `force_rate_limit`, `force_timeout`, and `seed` to reproduce transient/persistent failures.

Scenarios
- Happy paths: `happy-normal-success`, `happy-batch-success`, `happy-fallback-recovery`.
- Recovery tests: `recovery-transient-timeout`, `recovery-429-backoff`, `recovery-parse-replan`.
- Budget tests: `budget-max-tool-calls`, `budget-max-runtime`.
- Impossible cases: `impossible-invalid-merchant`, `impossible-empty-content`, `impossible-broken-schema`.

Scoring
- `score_scenario` inspects `AgentState` history for partial report, halt reasons, failure kinds anywhere in the run (fixed to avoid last-observation false negatives).
- Aggregates: pass/fail/warning, tool failure distribution, average retries, average latency, partial completion rate.

Replay and traces
- All runs write `eval_results/latest.json`, `eval_results/summary.txt`, and per-scenario traces under `eval_results/traces/`.
- Traces are replayable JSON snapshots of `AgentState` allowing post-mortem analysis.

---

## 7. Observability

Terminal dashboard
- Implemented in `app/ui/dashboard.py` using `rich.Live`.
- Panels:
	- Global System State: active/completed/failed merchants, phase, runtime, budget progress, token costs.
	- Live Loop Timeline: recent steps with timestamps, tool, latency, outcome, token estimate.
	- Merchant Status: per-merchant current tool, classification, retries, fallback chain, confidence, and status.
	- Tool Metrics: per-tool success/failure counts, avg latency, retry frequency, timeouts.
	- Recovery Events: retries, replans, fallbacks, degrade events, and budget halts.

Event streaming
- `AgentLoop._emit` constructs `LoopEvent` dataclasses and logs them via structured `JsonEventFormatter`.
- Registered listeners receive `(LoopEvent, AgentState)` and `ObservabilityStore` ingests events for aggregation.

Metrics
- Token estimates and an estimated USD cost (configurable `usd_per_token`) are computed live.
- Recovery frequency, throughput, and partial completion rates are computed from merchant snapshots and event history.

---

## 8. Cost Analytics

Assumptions
- Token cost baseline: $0.000002 per token (configurable in `ObservabilityStore`).
- Average token estimate per merchant: measured from recent runs (see `eval_results/latest.json`).

Table: sample cost estimates (rounded)

| Unit | Tokens | Cost (USD) |
|---|---:|---:|
| Single merchant (avg) | 1,200 | $0.0024 |
| Small batch (10 merchants) | 12,000 | $0.024 |
| Full eval suite (13 scenarios) | 10,000 | $0.02 |
| Weekly run (100 merchants/day * 7) | 840,000 | $1.68 |

Model routing rationale
- Use local deterministic tools where possible (cache, mock DB) to minimize external LLM costs.
- Only route to heavier models for tasks requiring semantic classification (not implemented in core) — keep orchestration deterministic and low-cost.

---

## 9. Performance Metrics (observed)

Source: `eval_results/latest.json` (sample run)

- Average latency (per action): ~60 ms
- Average retries per merchant: 0.867
- Recovery success rate: 100% (on validated scenarios)
- Throughput: varies by hardware; sample: 3 merchants in ~1s (IO mocked)
- Partial completion rate: 100% (agents produce partial reports when needed)

---

## 10. What Broke First (Real debugging timeline)

1. Duplicate/stale orchestrator class collision
- Symptom: Import/runtime mismatches and unexpected behavior during orchestration wiring.
- Root cause: Multiple definitions of `AgentOrchestrator` left behind after refactor.
- Debugging: Grep for duplicate symbols, reproduce import path errors, remove duplicates.
- Fix: Consolidated orchestrator into a single class in `app/orchestrator/engine.py`.

2. Loop wiring prevented dynamic attributes
- Symptom: `slots=True` prevented assignment of runtime-injected properties (like `self.loop` and event listeners).
- Root cause: premature use of dataclass `slots` in orchestrator/recovery objects.
- Debugging: traced AttributeError occurrences at runtime and removed `slots` where dynamic assignment needed.
- Fix: remove `slots=True` or use explicit attributes.

3. Policy halt emission bug
- Symptom: Dashboard never saw `HALT` events for normal completion — only budget halts were visible.
- Root cause: When `DecisionPolicy` returned `should_stop`, loop set `halted=True` but did not emit a `halt` event.
- Debugging: Reproduced with happy-path scenarios; added logging in loop termination path.
- Fix: Emit explicit `halt` events with partial report and final summary.

4. Scoring false negatives
- Symptom: Recovery scenarios failed scoring even though transient errors occurred earlier.
- Root cause: `score_scenario` checked only the final observation, not historical observations.
- Debugging: Inspect `AgentState.observations` and `tool_history`, reproduce failure by replaying eval trace.
- Fix: Broaden scoring to look for failure kinds anywhere in `state.observations` or `tool_history`.

5. Telemetry normalization issues
- Symptom: Decision labels in timeline displayed `DecisionKind.HALT` instead of `HALT`.
- Root cause: Enum objects were serialized with module prefixes.
- Debugging: Inspect `LoopEvent` payloads and renderers; normalize enum names when ingesting.
- Fix: Add `_normalize_enum_name` helper in `ObservabilityStore`.

6. Schema fallback issue with `JsRenderTool`
- Symptom: `JsRenderTool` required `html` input; fallback chains that relied on cache-only flows failed.
- Root cause: Over-strict input schema for `JsRenderRequest`.
- Debugging: Reproduce fallback chain and identify missing `html` in planner paths.
- Fix: Make `html` optional in `JsRenderRequest` so rendering can operate on cached or origin content when available.

---

## 11. What I Would Improve With 2 More Weeks

- Distributed event bus (Kafka/Redis streams) for cross-process observability and long-term replayability.
- Persistent replay storage (append-only trace store) for full deterministic replays and long-term analysis.
- True browser-rendering integration (Playwright/Chromium) for real JS-heavy merchant pages.
- Adaptive planning: learn which tools/fallbacks work per merchant and prefer efficient paths.
- Semantic recovery memory: keep a small indexed memory of prior recoveries to avoid repeated fallbacks.
- Distributed eval infra: parallel scenario execution, cloud runners, cost accounting per run.

---

## 12. Quickstart (under 15 minutes)

Prereqs: Python 3.11+, `pip`.

```bash
git clone <repo-url> grabon
cd grabon
python -m venv .venv
.venv\Scripts\activate   # Windows
pip install -r requirements.txt
python -m compileall app main.py
```

Run local quickchecks

```bash
# Describe the orchestrator
python main.py --mode describe

# Run live dashboard for a small batch
python main.py --mode live

# Run the eval harness and write reports
python main.py --mode eval
```

---

## 13. Demo Commands

- Single merchant run (programmatic)

```python
from app.orchestrator.engine import AgentOrchestrator
from app.config import Settings
orchestrator = AgentOrchestrator(Settings())
state = asyncio.run(orchestrator.run_merchant("amazon", "Amazon"))
print(state.final_summary)
```

- Batch run (terminal dashboard)

```bash
python main.py --mode live
```

- Eval run

```bash
python main.py --mode eval
# or run eval runner directly
python -c "from app.evals.runner import main; main()"
```

- Failure injection example (edit scenario to set `force_rate_limit`)

```bash
# Modify scenario in app/evals/scenarios.py to set `force_rate_limit=True` for a merchant
python main.py --mode eval
```

---

## Appendix: Artifacts

- `eval_results/latest.json`, `eval_results/summary.txt`, and `eval_results/traces/*.json` — persistent eval artifacts.
- `docs/sample_telemetry.log` and `sample_outputs/observability_samples.log` — curated sample event logs used for submission.
- `app/ui/README.md` — details on the observability implementation.


## 14. Clean Directory Tree

```text
.
├── README.md
├── SUBMISSION_NOTES.md
├── Dockerfile
├── Makefile
├── docker-compose.yml
├── docs/
├── eval_results/
├── sample_outputs/
├── app/
├── main.py
├── run.py
├── requirements.txt
├── requirements-dev.txt
└── .env.example
```

The final submission intentionally excludes virtual environments, caches, local IDE folders, and transient logs.

