# Final Demo Sequence

## 1) Validate the repo

```bash
git status --short
python run.py validate
```

Expected output:
- `git status --short` returns no lines.
- `python run.py validate` exits successfully with no import or environment errors.

## 2) Eval demo flow

```bash
python run.py eval
```

Expected output:
- Deterministic scenario suite completes.
- `eval_results/summary.txt` reports the pass/fail summary.
- `eval_results/latest.json` is refreshed.

## 3) Recovery demo flow

```bash
python run.py inject-failure --timeout
python run.py eval
```

Expected output:
- The eval run shows recovery handling for timeout-style failures.
- Traces in `eval_results/traces/` capture retry / fallback / replan events.

## 4) Dashboard demo flow

```bash
python run.py dashboard
```

Expected output:
- Rich dashboard opens in the terminal.
- Live loop timeline, recovery events, and tool metrics render without crashing.

## 5) Merchant demo flow

```bash
python run.py merchant --name myntra
```

Expected output:
- The merchant run completes and emits a final deal classification summary.
- `docs/myntra_trace.json` remains available as a representative artifact.
