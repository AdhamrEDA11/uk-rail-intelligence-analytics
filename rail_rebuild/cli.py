"""Command line: python -m rail_rebuild <command>.

    all        the whole chain: preflight, rebuild, model, notebooks, publish
    rebuild    load, clean, export the CSV, audit
    model      staging tables -> star schema, with assertions
    ml         run both notebooks, build the five ml_* tables
    publish    export the ten report tables and write the manifest
    preflight  what this machine is missing, before anything is touched
    audit      re-run the data checks against the current database
    export     rewrite the cleaned CSVs from the current database
    profile    the exploratory queries, change nothing
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from . import config as config_mod
from . import ml as ml_mod
from . import model as model_mod
from . import pipeline, preflight, publish as publish_mod
from .engine import get_engine


def _headline(statement: str) -> str:
    """First comment line of a profiling statement that actually says something."""
    for line in statement.splitlines():
        text = line.lstrip("- ").strip()
        if text and any(ch.isalnum() for ch in text):
            return text
    return "(no comment)"


def _run_info() -> dict:
    return {
        "github_run_id": os.environ.get("GITHUB_RUN_ID"),
        "github_run_url": (
            f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/"
            f"{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
            if os.environ.get("GITHUB_RUN_ID")
            else None
        ),
        "commit": os.environ.get("GITHUB_SHA"),
    }


def _print_checks(title: str, checks: list[dict]) -> None:
    print(f"\n{title}")
    for item in checks:
        print(f"  [{'PASS' if item['ok'] else 'FAIL'}] {item['check']}: {item['detail']}")


def _run_all(cfg, push: bool) -> int:
    started = time.perf_counter()

    failure = preflight.first_failure(preflight.run(cfg))
    if failure:
        print(failure, file=sys.stderr)
        return 2

    report = pipeline.rebuild(cfg, fresh=True, verbose=True)
    if not report["passed"]:
        return 1

    engine = get_engine(cfg)
    engine.open()
    try:
        model_report = model_mod.build(engine, cfg)
        _print_checks("MODEL", model_report["checks"])
        if not model_report["passed"]:
            print(f"\nMODEL FAILED: {', '.join(model_report['failures'])}")
            return 1

        published = publish_mod.export_tables(engine, cfg, cfg.publish_dir)
    finally:
        engine.close()

    ml_mod.prepare_data(cfg)
    ml_mod.run_notebooks(cfg)
    written = ml_mod.build_tables(cfg)
    ml_report = ml_mod.checks(cfg)
    _print_checks("MACHINE LEARNING", ml_report["checks"])
    if not ml_report["passed"]:
        print(f"\nML FAILED: {', '.join(ml_report['failures'])}")
        return 1
    print("  tables: " + ", ".join(f"{name} ({rows:,} rows)" for name, rows in written.items()))

    published.update(publish_mod.copy_ml(cfg, cfg.build_dir / "ml", cfg.publish_dir))
    manifest = publish_mod.write_manifest(cfg, cfg.publish_dir, published, model_report, _run_info())

    print("\nPUBLISHED")
    for name, info in published.items():
        print(f"  {name:<32} {info['rows']:>7,} rows  {info['bytes']:>9,} bytes  {info['sha256'][:12]}")
    print(f"  manifest: {manifest}")

    head = None
    if push:
        message = f"publish {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}"
        if os.environ.get("GITHUB_RUN_ID"):
            message += f" run {os.environ['GITHUB_RUN_ID']}"
        head = publish_mod.push(cfg.publish_dir, publish_mod.remote_url(), message=message)
        print(f"  pushed to {publish_mod.remote_url()} at {head[:12]}")

    summary = {
        "run": _run_info(),
        "passed": True,
        "seconds": round(time.perf_counter() - started, 1),
        "data": {k: report.get(k) for k in ("raw_rows", "clean_rows", "csv_sha256")},
        "model": model_report,
        "ml": ml_report,
        "published": published,
        "published_commit": head,
        "manifest": str(manifest),
    }
    out = cfg.build_dir / "run.json"
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nRUN OK in {summary['seconds']}s  ->  {out}")
    return 0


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

    p_all = sub.add_parser("all", help="the whole chain, end to end", parents=[common])
    p_all.add_argument("--push", action="store_true", help="push the published tables")

    p_rebuild = sub.add_parser("rebuild", help="load, clean, export and audit", parents=[common])
    p_rebuild.add_argument("--fresh", action="store_true", help="start from an empty database")
    p_rebuild.add_argument("--quiet", action="store_true")

    sub.add_parser("model", help="build the star schema and assert it", parents=[common])
    p_ml = sub.add_parser("ml", help="run the notebooks and build the ml_* tables", parents=[common])
    p_ml.add_argument("--skip-notebooks", action="store_true")
    p_publish = sub.add_parser("publish", help="export the report tables and the manifest", parents=[common])
    p_publish.add_argument("--push", action="store_true")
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

    if args.command == "all":
        return _run_all(cfg, push=args.push)

    if args.command == "rebuild":
        # Nothing is created, dropped or written before this passes.
        failure = preflight.first_failure(preflight.run(cfg))
        if failure:
            print(failure, file=sys.stderr)
            return 2
        report = pipeline.rebuild(cfg, fresh=args.fresh, verbose=not args.quiet)
        return 0 if report["passed"] else 1

    if args.command == "model":
        engine = get_engine(cfg)
        engine.open()
        try:
            result = model_mod.build(engine, cfg)
        finally:
            engine.close()
        _print_checks("MODEL", result["checks"])
        return 0 if result["passed"] else 1

    if args.command == "ml":
        if not args.skip_notebooks:
            ml_mod.prepare_data(cfg)
            ml_mod.run_notebooks(cfg)
        written = ml_mod.build_tables(cfg)
        result = ml_mod.checks(cfg)
        _print_checks("MACHINE LEARNING", result["checks"])
        for name, rows in written.items():
            print(f"  wrote {name}: {rows:,} rows")
        return 0 if result["passed"] else 1

    if args.command == "publish":
        engine = get_engine(cfg)
        engine.open()
        try:
            tables = publish_mod.export_tables(engine, cfg, cfg.publish_dir)
        finally:
            engine.close()
        tables.update(publish_mod.copy_ml(cfg, cfg.build_dir / "ml", cfg.publish_dir))
        manifest = publish_mod.write_manifest(cfg, cfg.publish_dir, tables, None, _run_info())
        for name, info in tables.items():
            print(f"  {name:<32} {info['rows']:>7,} rows  {info['sha256'][:12]}")
        print(f"  manifest: {manifest}")
        if args.push:
            head = publish_mod.push(cfg.publish_dir, publish_mod.remote_url())
            print(f"  pushed at {head[:12]}")
        return 0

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
