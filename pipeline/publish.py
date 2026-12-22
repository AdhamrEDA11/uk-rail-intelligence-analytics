"""Publish the ten tables the report reads.

The report is the only thing that stays on Adham's machine, so everything it
needs has to be waiting for it somewhere public and stable. This writes one CSV
per table plus a manifest, and pushes them to the data repository
(AdhamrEDA11/rail-intelligence-data). Power BI reads the raw URLs; nothing on
the laptop has to be installed, signed in or configured.

Column names and order are the report's own, taken from its ten queries, not
from the tables: a CSV is read by name, and a renamed column breaks a visual
instead of failing loudly.

Format decisions, all of them for the report's benefit:
  dates      YYYY-MM-DD        (no locale, no ambiguity)
  times      HH:MM:SS
  booleans   TRUE / FALSE
  decimals   dot, no thousands separator
  NULL       empty cell
  encoding   UTF-8, no BOM, LF
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path

from config import Config

# table -> [(column, kind)] exactly as the report's queries name them
TABLES: dict[str, list[tuple[str, str]]] = {
    "fact_journey": [
        ("transaction_id", "text"), ("purchase_date", "date"), ("purchase_time", "time"),
        ("purchase_type", "text"), ("payment_method", "text"), ("railcard", "text"),
        ("ticket_class", "text"), ("ticket_type", "text"), ("price", "num"),
        ("dep_station_key", "int"), ("arr_station_key", "int"), ("journey_date", "date"),
        ("dep_time", "time"), ("sched_arr_time", "time"), ("actual_arr_time", "time"),
        ("delay_minutes", "num"), ("journey_status", "text"), ("delay_reason", "text"),
        ("refund_requested", "bool"),
    ],
    "dim_station": [
        ("station_key", "int"), ("station_name", "text"), ("station_code", "text"),
        ("latitude", "num"), ("longitude", "num"),
    ],
    "dim_date": [
        ("Date", "date"), ("Year", "int"), ("Month", "int"), ("DayName", "text"),
    ],
    "fact_weather_daily": [
        ("station_key", "int"), ("weather_date", "date"), ("temp_mean_c", "num"),
        ("precip_mm", "num"), ("wind_max_kmh", "num"),
    ],
    "station_nearby_places": [
        ("nearby_place_id", "int"), ("station_key", "int"), ("place_name", "text"),
        ("category", "text"), ("description", "text"), ("rating", "num"),
        ("reviews_count", "int"), ("distance_km", "num"), ("opening_hours", "text"),
        ("closing_hours", "text"), ("maps_url", "text"),
    ],
}

# The five ML tables are written by rail_rebuild/ml.py, not queried from the
# database; they are listed here so the manifest covers every published file.
ML_TABLES = [
    "ml_may_summary", "ml_class_demand", "ml_model_comparison",
    "ml_monthly_totals", "ml_daily_actual_and_forecast",
]


def _cell(value, kind: str) -> str:
    if value is None:
        return ""
    if kind == "date":
        if isinstance(value, (dt.date, dt.datetime)):
            return value.strftime("%Y-%m-%d")
        return str(value)[:10]
    if kind == "time":
        if isinstance(value, dt.time):
            return value.strftime("%H:%M:%S")
        if isinstance(value, dt.timedelta):
            seconds = int(value.total_seconds())
            return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
        return str(value)
    if kind == "bool":
        return "TRUE" if bool(value) else "FALSE"
    if kind == "int":
        return str(int(value))
    if kind == "num":
        if isinstance(value, Decimal):
            value = float(value)
        text = f"{float(value):.6f}".rstrip("0").rstrip(".")
        return text if text not in ("", "-") else "0"
    text = str(value)
    if any(ch in text for ch in [",", '"', "\n", "\r"]):
        return '"' + text.replace('"', '""') + '"'
    return text


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def export_tables(engine, cfg: Config, out_dir: Path) -> dict[str, dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, dict] = {}
    for table, columns in TABLES.items():
        names = [c for c, _ in columns]
        select = ", ".join(f"[{name}]" for name in names)
        order = " ORDER BY " + ("[Date]" if table == "dim_date" else f"[{names[0]}]")
        rows = engine.query(f"SELECT {select} FROM dbo.{table}{order}")
        path = out_dir / f"{table}.csv"
        with open(path, "w", newline="", encoding="utf-8") as fh:
            fh.write(",".join(names) + "\n")
            for row in rows:
                fh.write(",".join(_cell(v, kind) for v, (_, kind) in zip(row, columns)) + "\n")
        result[table] = {
            "rows": len(rows),
            "bytes": path.stat().st_size,
            "sha256": _sha256(path),
        }
    return result


def copy_ml(cfg: Config, ml_dir: Path, out_dir: Path) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for table in ML_TABLES:
        source = ml_dir / f"{table}.csv"
        if not source.exists():
            raise FileNotFoundError(f"{source} is missing: the ML step did not run")
        target = out_dir / source.name
        shutil.copyfile(source, target)
        result[table] = {
            "rows": max(sum(1 for _ in open(target, encoding="utf-8")) - 1, 0),
            "bytes": target.stat().st_size,
            "sha256": _sha256(target),
        }
    return result


def write_manifest(
    cfg: Config,
    out_dir: Path,
    tables: dict[str, dict],
    model_report: dict | None,
    run_info: dict | None = None,
) -> Path:
    manifest = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "generated_by": "rail-intelligence-rebuild",
        "source": {
            "repository": "https://github.com/Youseff-Elgabry/UK_Train_Rides_Project",
            "commit": _sources_commit(cfg),
        },
        "run": run_info or {},
        "tables": tables,
        "totals": {
            "journeys": (model_report or {}).get("tables", {}).get("fact_journey"),
            "revenue": (model_report or {}).get("revenue"),
            "affected_journeys": (model_report or {}).get("affected"),
            "date_range": (model_report or {}).get("dim_date"),
        },
        "note": (
            "Data tables published by the scheduled pipeline. The Power BI report "
            "reads these files by URL; refresh it to pick up a new run."
        ),
    }
    path = out_dir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return path


def _sources_commit(cfg: Config) -> str:
    try:
        import tomllib as toml
    except ModuleNotFoundError:  # Python 3.10
        import tomli as toml
    with open(cfg.root / "config" / "sources.toml", "rb") as fh:
        return toml.load(fh)["upstream"]["commit"]


def push(out_dir: Path, remote: str, branch: str = "main", message: str = "publish") -> str:
    """Force-push one squashed commit holding exactly the current files.

    A data repository that keeps every run's copy of a 31,653-row CSV grows
    without bound; the report only ever wants the newest one. So each run
    replaces the branch with a single commit.
    """
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        subprocess.run(["git", "init", "--quiet", "-b", branch], cwd=work, check=True)
        for path in sorted(out_dir.iterdir()):
            if path.is_file():
                shutil.copyfile(path, work / path.name)
        subprocess.run(["git", "add", "-A"], cwd=work, check=True)
        subprocess.run(
            ["git", "-c", "user.name=rail-intelligence", "-c", "user.email=actions@users.noreply.github.com",
             "commit", "--quiet", "-m", message],
            cwd=work, check=True,
        )
        subprocess.run(["git", "push", "--quiet", "--force", remote, f"HEAD:{branch}"], cwd=work, check=True)
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=work, check=True, capture_output=True, text=True
        ).stdout.strip()
    return head


def remote_url() -> str:
    return os.environ.get(
        "RAIL_DATA_REMOTE", "git@github.com:AdhamrEDA11/rail-intelligence-data.git"
    )


def run_info() -> dict:
    """Which run produced this, so the manifest can be traced back to a job."""
    run_id = os.environ.get("GITHUB_RUN_ID")
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    return {
        "github_run_id": run_id,
        "github_run_url": f"{server}/{repo}/actions/runs/{run_id}" if run_id else None,
        "commit": os.environ.get("GITHUB_SHA"),
    }
