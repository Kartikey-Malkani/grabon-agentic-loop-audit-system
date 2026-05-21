# Final Submission Checklist

- Repository: clean, linted, and tests passing
- README: includes setup and run instructions
- Virtualenv: `.venv` used; `requirements.txt` and `requirements-dev.txt` included
- Startup validation: `scripts/validate_startup.py` passes
- Artifacts: `docs/sample_eval_summary.txt`, `docs/sample_eval_report.json`, `docs/myntra_trace.json`, `docs/sample_telemetry.log`
- Demo commands:
  - `python -m venv .venv` then install
  - `.venv\Scripts\python .\run.py eval`
  - `.venv\Scripts\python .\run.py merchant --name myntra`
  - `.venv\Scripts\python .\run.py dashboard`
- Loom: recording of demo + narration available (link to be added)
