# Loom Walkthrough Notes

1. Start: show README and `.venv` setup
2. Run `scripts/validate_startup.py` to show environment checks
3. Run `python .\run.py eval` — show passing summary and `eval_results/latest.json`
4. Run `python .\run.py merchant --name myntra` — show merchant trace in `docs/myntra_trace.json`
5. Open `python .\run.py dashboard` — demonstrate live loop and recovery traces
6. Narration points: budget enforcement, policy-driven decisions, recovery events, deterministic eval harness
7. End: point to docs/ and eval_results/ artifacts for reviewer reproducibility
