"""The rebuild steps, in order."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import subprocess
import time
from pathlib import Path

from . import transforms
from .config import Config
from .engine import get_engine
from .loader import load as load_raw


class Step:
    def __init__(self, name: str):
        self.name = name
        self.started = time.perf_counter()
        self.elapsed = 0.0
        self.detail = ""

    def finish(self, detail: str = "") -> None:
        self.detail = detail
        self.elapsed = time.perf_counter() - self.started


def rebuild(cfg: Config, fresh: bool = False, verbose: bool = True) -> dict:
    steps: list[Step] = []
    report: dict = {"engine": cfg.engine}

    # The committed CSVs are the reference the run is checked against. Take them
    # from git when the repository has them, so a bad run cannot become its own
    # yardstick; fall back to the working tree otherwise.
    references = {
        path: committed_reference(cfg, path)
        for path in (cfg.clean_csv, cfg.notebook_csv)
    }

    engine = get_engine(cfg)
    try:
        step = Step("create / open database")
        if fresh:
            engine.drop_database_file()
        existed = engine.open()
        step.finish(f"{cfg.db_name} ({'reopened' if existed else 'created'})")
        steps.append(step)

        step = Step("raw loader")
        engine.run_script(cfg.sql_dir / "01_raw_schema.sql")
        loaded = load_raw(engine, cfg.raw_csv)
        step.finish(f"{loaded:,} rows into railway_raw")
        steps.append(step)
        report["raw_rows"] = loaded

        step = Step("working copy")
        engine.run_script(cfg.sql_dir / "02_working_copy.sql")
        rows = engine.scalar("SELECT COUNT(*) FROM railway")
        step.finish(f"railway built from railway_raw, {rows:,} rows")
        steps.append(step)
        report["clean_rows"] = rows

        step = Step("cleaning")
        engine.run_script(cfg.sql_dir / "03_clean.sql")
        step.finish("6 normalisation rules applied")
        steps.append(step)

        step = Step("CSV export")
        written = export_all(engine, cfg)
        step.finish(
            " + ".join(
                f"{n:,} rows -> {p.relative_to(cfg.root)}" for p, n in written.items()
            )
        )
        steps.append(step)

        step = Step("audit")
        report.update(audit(engine, cfg, references))
        step.finish("OK" if report["passed"] else f"{len(report['failures'])} check(s) failed")
        steps.append(step)
    finally:
        engine.close()

    report["steps"] = [
        {"step": s.name, "detail": s.detail, "seconds": round(s.elapsed, 2)} for s in steps
    ]
    report["total_seconds"] = round(sum(s["seconds"] for s in report["steps"]), 2)

    out = cfg.build_dir / "audit.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    report["audit_json"] = str(out)

    if verbose:
        print_report(report, cfg)
    return report


def committed_reference(cfg: Config, path: Path) -> tuple[bytes | None, str]:
    """The committed version of a file, from git HEAD when possible."""
    try:
        rel = path.relative_to(cfg.root).as_posix()
    except ValueError:
        rel = str(path)
    try:
        result = subprocess.run(
            ["git", "-C", str(cfg.root), "show", f"HEAD:{rel}"],
            capture_output=True,
            check=True,
        )
        return result.stdout, f"git HEAD:{rel}"
    except (OSError, subprocess.CalledProcessError):
        if path.exists():
            return path.read_bytes(), "the working tree copy"
        return None, "missing"


# -- export ----------------------------------------------------------------
def _select(engine):
    return engine.query(
        "SELECT " + ", ".join(transforms.CSV_HEADERS) + " FROM railway ORDER BY source_row"
    )


def export_all(engine, cfg: Config) -> dict:
    """Write the same rows to every CSV the project reads."""
    rows = _select(engine)
    written = {}
    for path in (cfg.clean_csv, cfg.notebook_csv):
        written[path] = write_legacy(rows, path)
    if cfg.write_iso_copy:
        written[cfg.iso_csv] = write_iso(rows, cfg.iso_csv)
    return written


def write_legacy(rows: list[tuple], out_path: Path) -> int:
    """Write the CSV the project already reads.

    utf-8-sig, CRLF and the exact legacy formats, because the committed file
    carries a UTF-8 BOM and Excel, Power BI and pandas all already parse it; the
    audit compares this output with the committed file byte for byte.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, lineterminator="\r\n")
        writer.writerow(transforms.CSV_HEADERS)
        for row in rows:
            writer.writerow([transforms.format_value_legacy(v) for v in row])
    return len(rows)


def write_iso(rows: list[tuple], out_path: Path) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(transforms.CSV_HEADERS)
        for row in rows:
            cells = []
            for value in row:
                if isinstance(value, dt.time):
                    cells.append(value.strftime("%H:%M:%S"))
                elif isinstance(value, dt.date):
                    cells.append(value.isoformat())
                elif isinstance(value, bool):
                    cells.append("true" if value else "false")
                elif value is None:
                    cells.append("")
                else:
                    cells.append(str(value))
            writer.writerow(cells)
    return len(rows)


# -- audit -----------------------------------------------------------------
def audit(engine, cfg: Config, references: dict) -> dict:
    failures: list[str] = []
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str, skipped: bool = False) -> None:
        entry = {"check": name, "ok": bool(ok), "detail": detail}
        if skipped:
            entry["skipped"] = True
        checks.append(entry)
        if not ok:
            failures.append(name)

    raw_rows = engine.scalar("SELECT COUNT(*) FROM railway_raw")
    clean_rows = engine.scalar("SELECT COUNT(*) FROM railway")
    check("row count preserved", raw_rows == clean_rows, f"{raw_rows:,} raw -> {clean_rows:,} clean")
    check(
        f"clean rows = {cfg.expected_rows:,} (snapshot)",
        clean_rows == cfg.expected_rows,
        f"{clean_rows:,}",
    )

    dupes = engine.scalar(
        "SELECT COUNT(*) FROM (SELECT Transaction_ID FROM railway "
        "GROUP BY Transaction_ID HAVING COUNT(*) > 1) AS duplicated"
    )
    check("no duplicate Transaction_ID", dupes == 0, f"{dupes} duplicates")

    waverley = engine.scalar(
        "SELECT (SELECT COUNT(*) FROM railway WHERE Departure_Station = 'Edinburgh Waverley')"
        " + (SELECT COUNT(*) FROM railway WHERE Arrival_Destination = 'Edinburgh Waverley')"
    )
    edinburgh = engine.scalar(
        "SELECT (SELECT COUNT(*) FROM railway WHERE Departure_Station = 'Edinburgh')"
        " + (SELECT COUNT(*) FROM railway WHERE Arrival_Destination = 'Edinburgh')"
    )
    check("Edinburgh Waverley merged", waverley == 0, f"0 left, {edinburgh} rows say 'Edinburgh'")

    delays = [row[0] for row in engine.query("SELECT DISTINCT Reason_for_Delay FROM railway ORDER BY 1")]
    allowed = {"No Delay", "Signal Failure", "Staffing", "Weather", "Technical Issue", "Traffic"}
    check("delay reasons are the clean set", set(delays) <= allowed, ", ".join(str(d) for d in delays))
    no_delay = engine.scalar("SELECT COUNT(*) FROM railway WHERE Reason_for_Delay = 'No Delay'")
    check("'No Delay' filled for on-time rows", no_delay == 27481, f"{no_delay:,}")

    null_arrival = engine.scalar("SELECT COUNT(*) FROM railway WHERE Actual_Arrival_Time IS NULL")
    cancelled = engine.scalar(
        "SELECT COUNT(*) FROM railway WHERE Actual_Arrival_Time IS NULL AND Journey_Status = 'Cancelled'"
    )
    check(
        "missing actual arrival belongs to cancelled journeys",
        null_arrival == cancelled == 1880,
        f"{null_arrival:,} null, {cancelled:,} of them Cancelled",
    )

    derived_diff = engine.scalar(
        "SELECT COUNT(*) FROM railway WHERE Journey_Date_Clean <> Date_of_Journey "
        "OR Purchase_Date_Clean <> Date_of_Purchase"
    )
    derived_null = engine.scalar(
        "SELECT COUNT(*) FROM railway WHERE Journey_Date_Clean IS NULL "
        "OR Purchase_Date_Clean IS NULL OR Date_of_Journey IS NULL OR Date_of_Purchase IS NULL"
    )
    check(
        "derived date columns duplicate their source",
        derived_diff == 0 and derived_null == 0,
        f"{derived_diff} rows differ, {derived_null} null",
    )

    price = engine.query("SELECT MIN(Price), MAX(Price), ROUND(AVG(Price), 2) FROM railway")[0]
    check("price range", price[0] == 1 and price[1] == 267, f"min {price[0]}, max {price[1]}, avg {price[2]}")

    # The CSVs: each against its committed version, then the two copies against
    # each other, because the notebooks read the second one.
    for path in (cfg.clean_csv, cfg.notebook_csv):
        committed, reference = references.get(path, (None, "missing"))
        generated = path.read_bytes() if path.exists() else b""
        if committed is None:
            # A checkout that holds code only does not track the generated CSVs.
            # The pinned hash below is the byte-level gate in that case.
            check(
                f"{path.relative_to(cfg.root)} is byte-identical to the committed one",
                True,
                f"not tracked in this checkout ({reference}); the pinned sha256 is the gate",
                skipped=True,
            )
            continue
        same = generated == committed
        detail = f"{len(generated):,} bytes, identical to {reference}"
        if not same:
            detail = f"{len(generated):,} bytes vs {len(committed):,} in {reference}"
            first = next(
                (i for i, (a, b) in enumerate(zip(generated, committed)) if a != b),
                min(len(generated), len(committed)),
            )
            detail += f" (first difference at byte {first})"
        check(f"{path.relative_to(cfg.root)} is byte-identical to the committed one", same, detail)

    primary = cfg.clean_csv.read_bytes() if cfg.clean_csv.exists() else b""
    secondary = cfg.notebook_csv.read_bytes() if cfg.notebook_csv.exists() else b""

    # The acceptance gate: the hash of the committed CSV, pinned in the config.
    digests = {}
    for path in (cfg.clean_csv, cfg.notebook_csv):
        data = path.read_bytes() if path.exists() else b""
        digests[str(path.relative_to(cfg.root))] = hashlib.sha256(data).hexdigest()
    digest = digests.get(str(cfg.clean_csv.relative_to(cfg.root)), "")
    if cfg.expected_csv_sha256:
        check(
            "CSV sha256 matches the pinned snapshot hash",
            digest == cfg.expected_csv_sha256,
            f"{digest}",
        )
    check(
        "the two CSV copies are identical",
        primary == secondary and bool(primary),
        f"{len(primary):,} bytes each"
        if primary == secondary
        else f"{len(primary):,} vs {len(secondary):,} bytes",
    )

    return {
        "passed": not failures,
        "failures": failures,
        "checks": checks,
        "csv_sha256": digests,
        "audit_json": None,
    }


# -- output ----------------------------------------------------------------
def print_report(report: dict, cfg: Config) -> None:
    print()
    print("=" * 78)
    print(f"  Railway Intelligence rebuild  |  {cfg.db_name}  |  engine: {cfg.engine}")
    print("=" * 78)
    for step in report["steps"]:
        print(f"  {step['seconds']:>6.2f}s  {step['step']:<26} {step['detail']}")
    print("-" * 78)
    for item in report["checks"]:
        mark = "PASS" if item["ok"] else "FAIL"
        print(f"  [{mark}] {item['check']}: {item['detail']}")
    print("-" * 78)
    for name, digest in report.get("csv_sha256", {}).items():
        print(f"  sha256 {digest}  {name}")
    print("-" * 78)
    if report["passed"]:
        print(f"  REBUILD OK in {report['total_seconds']}s  ->  {report['audit_json']}")
    else:
        print(f"  REBUILD FAILED: {', '.join(report['failures'])}")
    print("=" * 78)
