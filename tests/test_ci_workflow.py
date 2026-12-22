"""The pipeline workflow is the automation itself, so its shape is pinned here.

Run: python3 tests/test_ci_workflow.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "pipeline.yml"

failures: list[str] = []


def expect(condition: bool, message: str) -> None:
    if not condition:
        failures.append(message)


def main() -> int:
    expect(WORKFLOW.exists(), "the workflow file is missing")
    if not WORKFLOW.exists():
        print("\n".join(f"FAIL {m}" for m in failures))
        return 1

    text = WORKFLOW.read_text(encoding="utf-8")

    # It has to run on its own: a schedule is the whole point.
    expect("schedule:" in text, "the workflow must run on a schedule, not only by hand")
    expect("cron:" in text, "the schedule must have a cron expression")
    expect("workflow_dispatch:" in text, "there must be a manual trigger for a first run")

    # And it has to run the whole chain, not just the cleaning.
    for command in (
        "python -m rail_rebuild all --push",
        "python scripts/fetch_sources.py",
        "python scripts/verify_acceptance.py",
        "python scripts/verify_published.py",
    ):
        expect(command in text, f"the workflow must run: {command}")

    # SQL Server is the project's engine and stays in the runner.
    expect("mcr.microsoft.com/mssql/server" in text, "SQL Server must run as a service container")

    # Exactly one secret: the deploy key that publishes the data repository.
    secrets = [line for line in text.splitlines() if "secrets." in line]
    expect(len(secrets) == 1, f"expected exactly one secret (the deploy key), found {len(secrets)}")
    expect("secrets.RAIL_DATA_DEPLOY_KEY" in text, "the deploy key secret must be the one used")

    # The published tables are data only.
    expect(
        "rail-intelligence-data" in text,
        "the workflow must publish to the data repository",
    )

    if failures:
        print("\n".join(f"FAIL {m}" for m in failures))
        return 1
    print("all workflow contract checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
