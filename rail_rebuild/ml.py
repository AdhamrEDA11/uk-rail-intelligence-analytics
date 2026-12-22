"""The ML layer: run the two notebooks, then shape their outputs for the report.

Two things happen here.

1. The notebooks are executed, not read. Before this, `01_forecasting.ipynb` and
   `02_recommender.ipynb` were run by hand in Jupyter and their outputs saved
   wherever the author clicked. Now the pipeline runs them headless against the
   CSV it has just built.

2. The five ml_* tables the report reads are derived from the notebook outputs.
   They have to be derived: the notebooks write q1_may_2024_totals.csv,
   q3_ticket_class_demand.csv, model_comparison.csv, q1_monthly_totals_with_may.csv
   and daily_actual_and_forecast.csv, while the report's queries read
   ml_may_summary.csv, ml_class_demand.csv, ml_model_comparison.csv,
   ml_monthly_totals.csv and ml_daily_actual_and_forecast.csv, with different
   column names and, in two cases, columns the notebook files do not contain.
   The gap was closed by hand once, in the author's Downloads folder. It is
   closed by code here, and the mapping is written down in MAPPINGS below.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

from .config import Config

NOTEBOOKS = ["01_forecasting.ipynb", "02_recommender.ipynb"]

# notebook output file -> report table, with the renames that were done by hand.
MAPPINGS = {
    "ml_may_summary": "q1_may_2024_totals.csv",
    "ml_class_demand": "q3_ticket_class_demand.csv",
    "ml_model_comparison": "model_comparison.csv",
}


class MLError(RuntimeError):
    pass


def prepare_data(cfg: Config) -> None:
    """The notebooks read railway-companion/data/*; put the pipeline's copies there."""
    data_dir = cfg.root / "railway-companion" / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    for source in (cfg.stations_csv, cfg.weather_csv, cfg.places_csv):
        target = data_dir / source.name
        target.write_bytes(source.read_bytes())


def run_notebooks(cfg: Config, timeout: int = 1800) -> None:
    workdir = cfg.root / "railway-companion"
    env = dict(os.environ, MPLBACKEND="Agg", PYTHONUNBUFFERED="1")
    for name in NOTEBOOKS:
        path = workdir / name
        if not path.exists():
            raise MLError(f"{path} is missing: run scripts/fetch_sources.py first")
        result = subprocess.run(
            [
                sys.executable, "-m", "jupyter", "nbconvert",
                "--to", "notebook", "--execute", "--inplace",
                f"--ExecutePreprocessor.timeout={timeout}",
                name,
            ],
            cwd=workdir, env=env, capture_output=True, text=True,
        )
        if result.returncode != 0:
            tail = (result.stderr or result.stdout or "").strip().splitlines()[-15:]
            raise MLError(f"{name} failed:\n" + "\n".join(tail))


def _fmt(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".") if value % 1 else str(int(value))
    return str(value)


def _write(df: pd.DataFrame, path: Path, columns: list[str]) -> int:
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise MLError(f"{path.name}: missing column(s) {missing}; has {list(df.columns)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        fh.write(",".join(_csv_cell(c) for c in columns) + "\n")
        for row in df[columns].itertuples(index=False):
            fh.write(",".join(_csv_cell(_fmt(v)) for v in row) + "\n")
    return len(df)


def _csv_cell(value: str) -> str:
    text = "" if value is None else str(value)
    if any(ch in text for ch in [",", '"', "\n"]):
        return '"' + text.replace('"', '""') + '"'
    return text


def build_tables(cfg: Config, out_dir: Path | None = None) -> dict[str, int]:
    """Turn the notebook outputs into the five tables the report reads."""
    outputs = cfg.root / "railway-companion" / "outputs"
    out_dir = out_dir or (cfg.build_dir / "ml")
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, int] = {}

    # -- ml_may_summary: the May totals with their 90% interval ---------------
    totals = pd.read_csv(outputs / "q1_may_2024_totals.csv")
    totals = totals.rename(columns={totals.columns[0]: "metric"})
    totals = totals.rename(columns={"low (90%)": "low_90", "high (90%)": "high_90", "per day": "per_day"})
    written["ml_may_summary"] = _write(
        totals, out_dir / "ml_may_summary.csv",
        ["metric", "forecast", "low_90", "high_90", "per_day"],
    )

    # -- ml_class_demand: already in the report's shape -----------------------
    classes = pd.read_csv(outputs / "q3_ticket_class_demand.csv")
    written["ml_class_demand"] = _write(
        classes, out_dir / "ml_class_demand.csv",
        ["ticket_class", "tickets", "revenue", "share of tickets %",
         "share of revenue %", "avg price (£)", "tickets per day"],
    )

    # -- ml_model_comparison: model/family -> Model/Type ----------------------
    comparison = pd.read_csv(outputs / "model_comparison.csv")
    comparison = comparison.rename(columns={"model": "Model", "family": "Type", "target": "Target"})
    written["ml_model_comparison"] = _write(
        comparison, out_dir / "ml_model_comparison.csv",
        ["Model", "Type", "Target", "MAE", "RMSE", "MAPE %", "Month total error %"],
    )

    # -- ml_monthly_totals: Jan-Apr actual plus May forecast ------------------
    monthly = pd.read_csv(outputs / "q1_monthly_totals_with_may.csv")
    label = monthly["date"].astype(str)
    # The report's own values, taken from its embedded table: month_label is the
    # short month ("Jan" .. "May (forecast)") and type is capitalised. They look
    # cosmetic and are not: a slicer or a legend filters on them.
    monthly = pd.DataFrame({
        "month": label,
        "tickets": monthly["tickets"].round().astype("Int64"),
        "revenue": monthly["revenue"].round().astype("Int64"),
        "type": ["Forecast" if "forecast" in value else "Actual" for value in label],
        "month_label": [value.replace(" 2024", "") for value in label],
        "month_no": range(1, len(monthly) + 1),
    })
    written["ml_monthly_totals"] = _write(
        monthly, out_dir / "ml_monthly_totals.csv",
        ["month", "tickets", "revenue", "type", "month_label", "month_no"],
    )

    # -- ml_daily_actual_and_forecast: actuals with no bounds, forecasts with
    daily = pd.read_csv(outputs / "daily_actual_and_forecast.csv")
    bounds = pd.read_csv(outputs / "q2_may_2024_daily_forecast.csv")
    bounds = bounds[["date", "tickets_low", "tickets_high", "revenue_low", "revenue_high"]]
    daily = daily.merge(bounds, on="date", how="left")
    daily["type"] = daily["type"].str.capitalize()   # "Actual" / "Forecast", as the report has it
    written["ml_daily_actual_and_forecast"] = _write(
        daily, out_dir / "ml_daily_actual_and_forecast.csv",
        ["date", "type", "tickets", "revenue", "tickets_low", "tickets_high",
         "revenue_low", "revenue_high", "tickets_standard", "tickets_first_class",
         "revenue_standard", "revenue_first_class"],
    )
    return written


def checks(cfg: Config, out_dir: Path | None = None) -> dict:
    """What the report's ML page depends on, asserted rather than eyeballed."""
    out_dir = out_dir or (cfg.build_dir / "ml")
    daily = pd.read_csv(out_dir / "ml_daily_actual_and_forecast.csv")
    monthly = pd.read_csv(out_dir / "ml_monthly_totals.csv")
    summary = pd.read_csv(out_dir / "ml_may_summary.csv")
    kind = daily["type"].astype(str).str.lower()
    actual = daily[kind == "actual"]
    forecast = daily[kind == "forecast"]

    items: list[dict] = []

    def check(name: str, ok: bool, detail: str) -> None:
        items.append({"check": name, "ok": bool(ok), "detail": detail})

    check("121 actual days (Jan-Apr 2024)", len(actual) == 121, f"{len(actual)}")
    check("31 forecast days (May 2024)", len(forecast) == 31, f"{len(forecast)}")
    check(
        "actual tickets sum to 31,653",
        int(actual["tickets"].sum()) == 31653,
        f"{int(actual['tickets'].sum()):,}",
    )
    check(
        "actual revenue sums to 741,921",
        abs(float(actual["revenue"].sum()) - 741921.0) < 1.0,
        f"{float(actual['revenue'].sum()):,.0f}",
    )
    check("monthly rows: 4 actual + 1 forecast", len(monthly) == 5, f"{len(monthly)}")
    monthly_kind = monthly["type"].astype(str).str.lower()
    check(
        "May forecast is in the monthly table",
        (monthly_kind == "forecast").sum() == 1,
        f"{(monthly_kind == 'forecast').sum()} forecast row(s)",
    )
    check("summary has rides, tickets, revenue", len(summary) == 3, ", ".join(summary["metric"]))
    failures = [i["check"] for i in items if not i["ok"]]
    return {"checks": items, "passed": not failures, "failures": failures}
