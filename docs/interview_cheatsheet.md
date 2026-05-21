# Interview Cheatsheet

- Architecture: `PLAN -> ACT -> OBSERVE -> DECIDE` loop implemented in `app/orchestrator/loop.py`
- State model: `app/models/state.py` (`AgentState` with `phase` compatibility shim)
- Policies: `DecisionPolicy` maps observation -> recovery decisions
- Planner: `ActionPlanner` composes next-tool steps based on `PlannerContext`
- Observability: `ObservabilityStore` + `TerminalDashboard` emit LoopEvent timeline
- Eval: deterministic `app/evals` suite; reproduces scenarios and outputs in `eval_results/`
- Key tradeoffs: deterministic tests vs real network calls; heavy model deps split into `requirements-models.txt`
- Troubleshooting:
  - If TUI errors about `phase`, ensure `AgentState.phase` exists
  - Run `scripts/validate_startup.py` to detect missing deps
