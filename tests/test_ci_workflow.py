"""The daily workflow is the automation itself, so its shape is pinned here.

Run: python3 tests/test_ci_workflow.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "daily.yml"
NOTEBOOKS = ["01_pull", "02_clean_load", "03_model", "04_forecast",
             "05_recommender", "06_publish", "07_verify"]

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

    expect("schedule:" in text, "the workflow must run on a schedule, not only by hand")
    expect("cron:" in text, "the schedule must have a cron expression")
    expect("workflow_dispatch:" in text, "there must be a manual trigger for a first run")

    # every step is a notebook, run in order
    for name in NOTEBOOKS:
        expect(f"notebooks/{name}.ipynb" in text, f"the workflow must run notebooks/{name}.ipynb")
        expect((ROOT / "notebooks" / f"{name}.ipynb").exists(), f"notebooks/{name}.ipynb is missing")
    order = [text.index(f"notebooks/{name}.ipynb") for name in NOTEBOOKS]
    expect(order == sorted(order), "the notebooks must run in order")

    # no .py step left in the workflow
    expect("python -m rail_rebuild" not in text, "the old module entry point must be gone")

    expect("mcr.microsoft.com/mssql/server" in text, "SQL Server must run as a service container")

    secrets = [line for line in text.splitlines() if "secrets." in line]
    expect(len(secrets) == 1, f"expected exactly one secret (the deploy key), found {len(secrets)}")
    expect("secrets.RAIL_DATA_DEPLOY_KEY" in text, "the deploy key secret must be the one used")
    expect("rail-intelligence-data" in text, "the workflow must publish to the data repository")

    if failures:
        print("\n".join(f"FAIL {m}" for m in failures))
        return 1
    print("all workflow contract checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
