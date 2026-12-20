"""The two safety rules, and the preflight that runs before anything else.

Run: python3 tests/test_guardrails.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rail_rebuild import config as config_mod  # noqa: E402
from rail_rebuild import engine as engine_mod  # noqa: E402
from rail_rebuild import preflight  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_sqlserver_engine import install_fake_pyodbc  # noqa: E402


def main() -> int:
    failures = []

    def expect(condition, message):
        if not condition:
            failures.append(message)

    base = config_mod.load()

    # 1. the shipped config targets the test database, not the project one
    expect(
        base.db_name != base.production_db,
        f"config target {base.db_name!r} must not be the project database",
    )
    expect(
        "test" in base.db_name.lower(),
        f"the target database name should say it is a test database: {base.db_name!r}",
    )

    # 2. preflight on the harness passes
    checks = preflight.run(base.with_engine("duckdb"))
    expect(preflight.first_failure(checks) is None, "the DuckDB harness preflight should pass")
    expect(all(isinstance(c.name, str) and c.name for c in checks), "every check needs a name")

    # 3. preflight on SQL Server says one clear sentence when it cannot run.
    #    On a machine with a working SQL Server this is None, which is fine.
    sentence = preflight.first_failure(preflight.run(base.with_engine("sqlserver")))
    if sentence is not None:
        expect(sentence.startswith("Cannot run: "), f"sentence should start with 'Cannot run:': {sentence}")
        expect("\n" not in sentence, "the failure must be a single line")
        expect(len(sentence) < 400, "the failure must be short enough to read once")

    # 4. the guard refuses to write into the project database
    install_fake_pyodbc([], db_exists=True)
    prod_cfg = type(base)(
        **{**base.__dict__, "engine": "sqlserver", "db_name": base.production_db}
    )
    eng = engine_mod.SQLServerEngine(prod_cfg)
    try:
        eng.open()
    except engine_mod.EngineError as exc:
        message = str(exc)
        expect("refusing to write into" in message, f"unexpected guard message: {message}")
        expect("\n" not in message.strip(), "the refusal must be one sentence")
        expect("--allow-production" in message, "the refusal must name the way through")
    else:
        failures.append("open() wrote into the project database without permission")

    # 5. --allow-production is the way through
    allowed = type(base)(
        **{**base.__dict__, "engine": "sqlserver", "db_name": base.production_db,
           "allow_production": True}
    )
    try:
        engine_mod.SQLServerEngine(allowed).open()
    except engine_mod.EngineError as exc:
        failures.append(f"--allow-production should get through, got: {exc}")

    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        print(f"\n{len(failures)} checks failed")
        return 1
    print("all guardrail checks passed")
    if sentence:
        print(f"\nthe one sentence this machine prints for the shipped engine:\n  {sentence}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
