import importlib
import os
import sys

REQUIRED_ENVS = [
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
]

RUNTIME_MODULES = {
    "pydantic": "pydantic",
    "rich": "rich",
    "httpx": "httpx",
    "bs4": "bs4",
    "tenacity": "tenacity",
}


def check_envs():
    missing = [k for k in REQUIRED_ENVS if not os.environ.get(k)]
    if missing:
        print("ERROR: Missing required environment variables:", ", ".join(missing))
        print("Please copy .env.example to .env and populate secrets.")
        return False
    print("Env check: OK")
    return True


def check_imports():
    failed = []
    for name, mod in RUNTIME_MODULES.items():
        try:
            importlib.import_module(mod)
        except Exception as e:
            failed.append((name, str(e)))
    if failed:
        print("ERROR: Missing runtime dependencies:")
        for name, err in failed:
            print(f" - {name}: {err}")
        print("Run: pip install -r requirements.txt")
        return False
    print("Imports: OK")
    return True


def main():
    ok_env = check_envs()
    ok_imp = check_imports()
    if ok_env and ok_imp:
        print("Startup validation passed.")
        return 0
    print("Startup validation failed.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
