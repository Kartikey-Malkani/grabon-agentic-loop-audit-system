# GitHub Submission Notes

## What Reviewers Should Run First

1. `python -m venv .venv`
2. `.venv\Scripts\pip install -r requirements.txt`
3. `.venv\Scripts\python run.py validate`

## Fastest Demo Commands

1. `.venv\Scripts\python run.py merchant --name myntra`
2. `.venv\Scripts\python run.py eval`

## Failure Injection Demo Commands

1. `.venv\Scripts\python run.py inject-failure --timeout`
2. `.venv\Scripts\python run.py eval`
3. Remove `eval_injection.json` after demo if created.

## Dashboard Demo Command

1. `.venv\Scripts\python run.py dashboard`

## Eval Demo Command

1. `.venv\Scripts\python run.py eval`
2. Inspect `eval_results/summary.txt` and `eval_results/latest.json`

## Submission Notes

- Place the Loom walkthrough link near the top of the repository description and in `docs/loom_walkthrough.md`.
- Keep `docs/` and `sample_outputs/` as reviewer-facing artifacts.
