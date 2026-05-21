#!/usr/bin/env python3
"""Convenience CLI wrapper for common repository commands.

This wrapper validates environment and dispatches to the project's main entrypoint(s).
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
MAIN_PY = ROOT / "main.py"
VALIDATE = ROOT / "scripts" / "validate_startup.py"
INJECT_FILE = ROOT / "eval_injection.json"


def run_main_with_env(env_updates=None, extra_args=None):
    env = os.environ.copy()
    if env_updates:
        env.update(env_updates)
    args = [sys.executable, str(MAIN_PY)]
    if extra_args:
        args.extend(extra_args)
    print("Running:", " ".join(args))
    return subprocess.run(args, env=env).returncode


def cmd_merchant(args):
    env = {"MERCHANT_NAME": args.name}
    # Attempt to call `main.py --mode live`; also pass merchant via env
    return run_main_with_env(env_updates=env, extra_args=["--mode", "live"])


def cmd_batch(args):
    return run_main_with_env(extra_args=["--mode", "live"])


def cmd_eval(args):
    extra = ["--mode", "eval"]
    if args.scenario:
        extra += ["--scenario", args.scenario]
    return run_main_with_env(extra_args=extra)


def cmd_dashboard(args):
    return run_main_with_env(extra_args=["--mode", "live"])


def cmd_inject_failure(args):
    payload = {
        "inject_timeout": args.timeout,
        "inject_rate_limit": args.rate_limit,
        "inject_schema_corrupt": args.schema_corrupt,
        "inject_budget_exceed": args.budget_exceed,
    }
    with open(INJECT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"Wrote injection overrides to {INJECT_FILE}")
    return 0


def cmd_validate(args):
    return subprocess.run([sys.executable, str(VALIDATE)]).returncode


def main():
    p = argparse.ArgumentParser(prog="run.py")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("merchant")
    s.add_argument("--name", required=True)
    s.set_defaults(func=cmd_merchant)

    s = sub.add_parser("batch")
    s.set_defaults(func=cmd_batch)

    s = sub.add_parser("eval")
    s.add_argument("--scenario", required=False)
    s.set_defaults(func=cmd_eval)

    s = sub.add_parser("dashboard")
    s.set_defaults(func=cmd_dashboard)

    s = sub.add_parser("inject-failure")
    s.add_argument("--timeout", action="store_true")
    s.add_argument("--rate-limit", dest="rate_limit", action="store_true")
    s.add_argument("--schema-corrupt", dest="schema_corrupt", action="store_true")
    s.add_argument("--budget-exceed", dest="budget_exceed", action="store_true")
    s.set_defaults(func=cmd_inject_failure)

    s = sub.add_parser("validate")
    s.set_defaults(func=cmd_validate)

    args = p.parse_args()
    if not getattr(args, "cmd", None):
        p.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
