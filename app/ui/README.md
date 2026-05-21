# Terminal Observability Layer

## Architecture

The terminal dashboard consumes real runtime events emitted by the live loop.

- `AgentLoop._emit(...)` emits structured events for plan, act, observe, decide, and halt transitions.
- Event listeners receive `(LoopEvent, AgentState)` and feed these updates into `ObservabilityStore`.
- `TerminalDashboard` renders Rich Live panels from `ObservabilityStore` snapshots.
- `EvalRunner` supports the same listener hook, so eval runs and production batch runs share the exact telemetry path.

## Modules

- `app/ui/dashboard.py`: Live dashboard controller, event sink, and layout renderer.
- `app/ui/metrics.py`: Real-time aggregation for system, merchant, tool, and recovery metrics.
- `app/ui/panels.py`: Rich panels and tables for timeline, merchants, budgets, recovery, and tool metrics.
- `app/ui/renderers.py`: Color-coded status and decision rendering helpers.

## Metrics Tracked

- Token estimate and estimated cost (`usd_per_token` in `ObservabilityStore`).
- Tool latency and per-tool average latency.
- Retry, replan, fallback, degrade, and halt event frequency.
- Merchant throughput (`completed merchants / minute`).
- Partial completion percentage.
- Average retries per merchant.
- Halt reasons distribution.
- Budget usage totals (`tool_calls/max_tool_calls`, `tokens/max_tokens`).

## Run

### Live batch dashboard

```bash
python main.py --mode live
```

### Live eval dashboard

```bash
python main.py --mode eval
```

### Programmatic usage

```python
from app.config import Settings
from app.orchestrator.engine import AgentOrchestrator
from app.ui.dashboard import TerminalDashboard

with TerminalDashboard() as dashboard:
    orchestrator = AgentOrchestrator(
        settings=Settings(),
        event_listeners=[dashboard.on_loop_event],
    )
    results = await orchestrator.run_batch([
        ("amazon", "Amazon"),
        ("myntra", "Myntra"),
    ])
```

## Validation Artifacts

- `eval_results/observability_samples.log` contains sample timeline and recovery events.
- `eval_results/traces/*.json` contain scenario traces for budget halts, impossible merchants, and recovery chains.
