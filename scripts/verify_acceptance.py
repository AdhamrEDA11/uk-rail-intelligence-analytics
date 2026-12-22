"""The acceptance gate. Run after the pipeline; exit 1 if anything drifted.

Checks, in order:
  1. build/audit.json says the run passed
  2. the audit ran the expected number of checks, and every one passed
  3. both tables hold the expected row count, asked directly of the database
  4. both CSVs hash to the value pinned in config/pipeline.toml

Independent of the pipeline's own reporting where it can be: the row counts come
from a fresh query, and the hashes are computed from the files on disk.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rail_rebuild import config as config_mod  # noqa: E402
from rail_rebuild.engine import get_engine  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--engine", default=None, choices=["sqlserver", "duckdb"])
    parser.add_argument("--expected-rows", type=int, default=None)
    parser.add_argument("--expected-checks", type=int, default=13)
    parser.add_argument(
        "--allow-production",
        action="store_true",
        help="the database under test is the project's own name, in a throwaway container",
    )
    args = parser.parse_args()

    cfg = config_mod.load(args.config)
    if args.engine:
        cfg = cfg.with_engine(args.engine)
    cfg = cfg.with_production_allowed(bool(args.allow_production))
    expected_rows = args.expected_rows or cfg.expected_rows

    failures: list[str] = []
    lines: list[tuple[bool, str, str]] = []

    def check(ok: bool, name: str, detail: str = "") -> None:
        lines.append((bool(ok), name, detail))
        if not ok:
            failures.append(name)

    # 1 and 2: the audit's own verdict
    audit_path = cfg.build_dir / "audit.json"
    if not audit_path.exists():
        check(False, "audit.json exists", str(audit_path))
    else:
        report = json.loads(audit_path.read_text(encoding="utf-8"))
        check(report.get("passed") is True, "audit passed", f"engine {report.get('engine')}")
        checks = report.get("checks", [])
        check(
            len(checks) == args.expected_checks,
            f"audit ran {args.expected_checks} checks",
            f"{len(checks)}",
        )
        failed = [c["check"] for c in checks if not c.get("ok")]
        check(not failed, "every audit check passed", ", ".join(failed))

    # 3: row counts, asked of the database directly
    engine = get_engine(cfg)
    engine.open()
    try:
        for table in ("railway_raw", "railway"):
            count = engine.scalar(f"SELECT COUNT(*) FROM {table}")
            check(count == expected_rows, f"{table} rows = {expected_rows:,}", f"{count:,}")
    finally:
        engine.close()

    # 4: the raw file the run was built from, against the pinned upstream copy
    if cfg.raw_csv.exists() and cfg.expected_raw_sha256:
        raw_digest = sha256(cfg.raw_csv)
        check(
            raw_digest == cfg.expected_raw_sha256,
            "the raw file matches the pinned upstream copy",
            raw_digest,
        )

    # 5: the CSVs on disk, against the pinned hash
    for path in (cfg.clean_csv, cfg.notebook_csv):
        if not path.exists():
            check(False, f"{path.name} exists", str(path))
            continue
        digest = sha256(path)
        check(
            digest == cfg.expected_csv_sha256,
            f"{path.relative_to(cfg.root)} sha256 matches the pinned hash",
            digest,
        )

    width = max(len(name) for _, name, _ in lines)
    for ok, name, detail in lines:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name.ljust(width)}  {detail}")

    if failures:
        print(f"\nACCEPTANCE FAILED: {len(failures)} check(s): {', '.join(failures)}")
        return 1
    print(f"\nACCEPTANCE PASSED: {len(lines)} checks, {expected_rows:,} rows, pinned CSV hash")
    return 0


if __name__ == "__main__":
    sys.exit(main())
