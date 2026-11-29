"""Clean CLI entrypoint (`python -m agent`) without runpy RuntimeWarning."""

from __future__ import annotations

import json

from agent.agent import run_agent
from agent.tool_contracts import reset_mock_store


def main() -> None:
    print("Running Invoice & Overdue Payment Follow-Up Agent (mode=full)...", flush=True)
    reset_mock_store()
    output = run_agent(mode="full", use_mock_llm=True)
    print(json.dumps(output, indent=2, default=str))


if __name__ == "__main__":
    main()
