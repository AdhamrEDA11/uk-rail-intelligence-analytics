"""Command line: python -m rail_rebuild <command>."""
from __future__ import annotations

import argparse
import sys

from . import config as config_mod
from . import pipeline, preflight
from .engine import get_engine


def _headline(statement: str) -> str:
    """First comment line of a profiling statement that actually says something."""
    for line in statement.splitlines():
        text = line.lstrip("- ").strip()
        if text and any(ch.isalnum() for ch in text):
            return text
    return "(no comment)"


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default=None, help="path to pipeline.toml")
    common.add_argument(
        "--engine",
        choices=["sqlserver", "duckdb"],
        default=None,
        help="override [database] engine for this run (duckdb needs no server)",
    )
    common.add_argument(
        "--allow-production",
        action="store_true",
        help="permit writing into the project's own database (refused by default)",
    )

    parser = argparse.ArgumentParser(
        prog="rail_rebuild",
        description="Rebuild the Railway Intelligence data layer from a fresh checkout.",
        parents=[common],
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_rebuild = sub.add_parser("rebuild", help="load, clean, export and audit", parents=[common])
    p_rebuild.add_argument("--fresh", action="store_true", help="start from an empty database")
    p_rebuild.add_argument("--quiet", action="store_true")

    sub.add_parser("preflight", help="check this machine before touching anything", parents=[common])
    sub.add_parser("audit", help="re-run the checks against the current database", parents=[common])
    sub.add_parser("profile", help="run the exploratory queries (sql/99_profiling.sql)", parents=[common])
    sub.add_parser("export", help="rewrite the CSVs from the current database", parents=[common])

    args = parser.parse_args(argv)
    cfg = config_mod.load(args.config)
    if args.engine:
        cfg = cfg.with_engine(args.engine)
    cfg = cfg.with_production_allowed(bool(args.allow_production))

    if args.command == "preflight":
        checks = preflight.run(cfg)
        print(preflight.report(checks))
        return 0 if not preflight.first_failure(checks) else 1

    if args.command == "rebuild":
        # Nothing is created, dropped or written before this passes.
        failure = preflight.first_failure(preflight.run(cfg))
        if failure:
            print(failure, file=sys.stderr)
            return 2
        report = pipeline.rebuild(cfg, fresh=args.fresh, verbose=not args.quiet)
        return 0 if report["passed"] else 1

    if args.command == "audit":
        references = {
            path: pipeline.committed_reference(cfg, path)
            for path in (cfg.clean_csv, cfg.notebook_csv)
        }
        engine = get_engine(cfg)
        engine.open()
        try:
            result = pipeline.audit(engine, cfg, references)
        finally:
            engine.close()
        for item in result["checks"]:
            print(f"[{'PASS' if item['ok'] else 'FAIL'}] {item['check']}: {item['detail']}")
        return 0 if result["passed"] else 1

    if args.command == "export":
        engine = get_engine(cfg)
        engine.open()
        try:
            written = pipeline.export_all(engine, cfg)
        finally:
            engine.close()
        for path, n in written.items():
            print(f"exported {n:,} rows to {path}")
        return 0

    if args.command == "profile":
        statements = [
            chunk.strip()
            for chunk in (cfg.sql_dir / "99_profiling.sql").read_text(encoding="utf-8").split(";")
        ]
        statements = [
            chunk
            for chunk in statements
            if chunk
            and not all(
                line.strip().startswith("--") or not line.strip()
                for line in chunk.splitlines()
            )
        ]
        engine = get_engine(cfg)
        engine.open()
        try:
            for statement in statements:
                print(f"\n--- {_headline(statement)[:100]}")
                rows = engine.query(statement)
                for row in rows[:20]:
                    print("   ", " | ".join("" if v is None else str(v) for v in row))
                if len(rows) > 20:
                    print(f"    ... {len(rows) - 20} more rows")
        finally:
            engine.close()
        return 0

    parser.error("unknown command")
    return 2


if __name__ == "__main__":
    sys.exit(main())
