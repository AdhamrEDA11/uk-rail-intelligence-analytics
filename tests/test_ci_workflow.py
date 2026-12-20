"""The CI workflow is the acceptance proof, so its shape is pinned here.

Run: python3 tests/test_ci_workflow.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "rebuild.yml"
GATE = ROOT / "scripts" / "verify_acceptance.py"


def main() -> int:
    failures = []

    def expect(condition, message):
        if not condition:
            failures.append(message)

    expect(WORKFLOW.exists(), "the workflow file is missing")
    if not WORKFLOW.exists():
        print("\n".join(f"FAIL {f}" for f in failures))
        return 1

    text = WORKFLOW.read_text(encoding="utf-8")

    try:
        import yaml
    except ModuleNotFoundError:
        yaml = None
    if yaml:
        job = yaml.safe_load(text)["jobs"]["rebuild"]
        expect(job["runs-on"] == "ubuntu-latest", "the job must run on a GitHub runner")
        image = job["services"]["sqlserver"]["image"]
        expect("mssql/server" in image, f"expected a SQL Server service container, got {image}")
        env = job["env"]
        expect(env.get("RAILWAY_DB_SERVER", "").startswith("localhost"), "the server must be the local container")
        expect(env.get("RAILWAY_DB_TRUSTED") == "no", "the runner must use SQL authentication")
        expect("ODBC Driver 18" in env.get("RAILWAY_DB_DRIVER", ""), "the runner installs driver 18")
        steps = " ".join(str(s.get("run", "")) for s in job["steps"])
    else:
        steps = text

    expect("python -m rail_rebuild rebuild" in steps, "the workflow must run the shipped pipeline")
    expect("scripts/verify_acceptance.py" in steps, "the workflow must run the acceptance gate")
    expect("--expected-checks 13" in steps, "the gate must assert all 13 audit checks")
    expect(
        "raw.githubusercontent.com" in steps and "Raw_Data/railway.csv" in steps,
        "the workflow must fetch the raw dataset, since the repo holds code only",
    )

    # No secrets: the whole point of the throwaway container.
    expect("secrets." not in text, "the workflow must not use repository secrets")
    expect("${{" not in text, "no expressions are needed; keep the workflow literal")

    # The gate itself must assert the three things acceptance means.
    gate = GATE.read_text(encoding="utf-8") if GATE.exists() else ""
    expect(GATE.exists(), "scripts/verify_acceptance.py is missing")
    expect("expected_csv_sha256" in gate, "the gate must compare against the pinned CSV hash")
    expect("expected_raw_sha256" in gate, "the gate must check the fetched raw file against its hash")
    expect('"railway_raw"' in gate and '"railway"' in gate, "the gate must count rows in both tables")
    expect("audit.json" in gate, "the gate must read the audit")
    expect("sys.exit" in gate or "return 1" in gate, "the gate must fail the job")

    # Every shell block must be valid bash; a syntax slip there is a red run.
    if yaml:
        import subprocess
        import tempfile

        for index, step in enumerate(yaml.safe_load(text)["jobs"]["rebuild"]["steps"]):
            script = step.get("run")
            if not script:
                continue
            with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as fh:
                fh.write(script)
                path = fh.name
            result = subprocess.run(["bash", "-n", path], capture_output=True, text=True)
            expect(result.returncode == 0, f"step {index} ({step.get('name')}) is not valid bash: {result.stderr.strip()}")
            Path(path).unlink()

    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        print(f"\n{len(failures)} checks failed")
        return 1
    print("all workflow contract checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
