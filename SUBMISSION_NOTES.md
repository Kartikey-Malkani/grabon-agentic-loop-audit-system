# SUBMISSION NOTES

## Assignment Selected
Autonomous Merchant Audit Agent

## Architecture Summary
- Explicit `PLAN -> ACT -> OBSERVE -> DECIDE` loop.
- `AgentState` tracks phase, budget, step history, tool history, observations, and final summary.
- `ActionPlanner` selects the next tool/action; `DecisionPolicy` decides retry, fallback, replan, degrade, or halt.
- `ObservabilityStore` and the Rich dashboard provide live execution visibility.
- `app/evals` provides deterministic scenarios, scoring, and trace generation for reviewer reproducibility.

## Setup Summary
1. Create the environment with Python 3.11.
2. Install dependencies with `pip install -r requirements.txt`.
3. For development and validation, install `requirements-dev.txt` as well.
4. Run `python run.py eval` to generate deterministic eval artifacts.
5. Run `python run.py merchant --name myntra` to replay a representative merchant trace.
6. Run `python run.py dashboard` to confirm the live observability path.

## Known Limitations
- The dashboard is terminal-based rather than web-based.
- Merchant runs depend on the configured tool chain and may vary if external content changes.
- The deterministic eval suite covers the submission scenarios, but it is not a full production benchmark.
- This submission favors reproducibility and observability over broader autonomous scope expansion.

## Recommended Demo Commands
```bash
python run.py eval
python run.py merchant --name myntra
python run.py dashboard
python run.py validate
```

## Estimated Runtime
- `python run.py eval`: about 1 to 2 minutes on a typical laptop.
- `python run.py merchant --name myntra`: usually under 30 seconds.
- `python run.py dashboard`: boots in a few seconds and can be left running for the demo.
- End-to-end reviewer walkthrough: about 5 to 10 minutes.

## Estimated Token Costs
- The system is mostly deterministic and tool-driven, so token usage is low compared with an LLM-heavy agent.
- Sample eval suite cost: about $0.02 at the documented baseline of $0.000002 per token.
- Single merchant run: about $0.002 to $0.003 in equivalent token cost.
- For the submission demo, expected token spend is well under $0.05.

## Included Artifacts
- `README.md`
- `requirements.txt`
- `requirements-dev.txt`
- `run.py`
- `Makefile`
- `Dockerfile`
- `docker-compose.yml`
- `docs/`
- `eval_results/`
- `sample_outputs/`

## Validation Status
- Deterministic eval suite: PASS
- Merchant trace replay: PASS
- Dashboard boot check: PASS
