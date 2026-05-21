from __future__ import annotations

import argparse
import asyncio

from app.config import Settings
from app.orchestrator.engine import AgentOrchestrator
from app.ui.dashboard import run_live_batch, run_live_eval


def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous merchant audit agent")
    parser.add_argument(
        "--mode", choices=["describe", "live", "eval"], default="describe"
    )
    args = parser.parse_args()

    settings = Settings()

    if args.mode == "describe":
        orchestrator = AgentOrchestrator(settings=settings)
        print(orchestrator.describe())
        return

    if args.mode == "live":
        merchants = [
            ("amazon", "Amazon"),
            ("myntra", "Myntra"),
            ("zomato", "Zomato"),
            ("unknown-merchant", "Unknown Merchant"),
        ]
        asyncio.run(run_live_batch(merchants, settings=settings))
        return

    asyncio.run(run_live_eval())


if __name__ == "__main__":
    main()
