"""Utility to read or write eval injection overrides.

Some tools in the codebase accept deterministic flags like `force_rate_limit`.
This file provides a single place for CI / reviewers to set injection flags
that the eval harness or tools can optionally read at runtime from
`eval_injection.json`.
"""

import json
from pathlib import Path

INJECT_FILE = Path("eval_injection.json")


def read():
    if not INJECT_FILE.exists():
        return {}
    return json.loads(INJECT_FILE.read_text(encoding="utf-8"))


def write(payload: dict):
    INJECT_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--set", nargs="*", help="key=value pairs to set")
    p.add_argument("--show", action="store_true")
    args = p.parse_args()
    if args.show:
        print(read())
    if args.set:
        payload = read()
        for kv in args.set:
            k, v = kv.split("=", 1)
            if v.lower() in ("true", "1", "yes"):
                val = True
            elif v.lower() in ("false", "0", "no"):
                val = False
            else:
                try:
                    val = int(v)
                except Exception:
                    val = v
            payload[k] = val
        write(payload)
        print("Updated injection overrides:", payload)
