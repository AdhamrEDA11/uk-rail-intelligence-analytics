"""The model: staging tables -> star schema, then assertions that fail the run.

The SQL is sql/04_model.sql. The checks here are the ones the original file only
printed for a human to look at ("SELECT COUNT(*) AS stations", "SELECT COUNT(*)
AS loaded"). They are the same numbers, turned into pass/fail so a run cannot end
green on a model that lost rows.
"""
from __future__ import annotations

import enrich
from config import Config

EXPECTED = {
    "dim_station": 31,
    "fact_weather_daily": 3751,
    "fact_journey": 31653,
    "station_nearby_places": 703,
}
EXPECTED_DIM_DATE_DAYS = 145          # 2023-12-08 .. 2024-04-30, the purchase/journey span
EXPECTED_REVENUE = 741921.00          # the figure the project documents quote
EXPECTED_AFFECTED = 4172              # Delayed 2,292 + Cancelled 1,880
EXPECTED_REFUNDS = 1118


def build(engine, cfg: Config) -> dict:
    staging = enrich.load(engine, cfg)
    engine.run_script(cfg.sql_dir / "04_model.sql")

    counts = {table: engine.scalar(f"SELECT COUNT(*) FROM dbo.{table}") for table in EXPECTED}
    revenue = float(engine.scalar("SELECT SUM(price) FROM dbo.fact_journey") or 0)
    affected = engine.scalar(
        "SELECT COUNT(*) FROM dbo.fact_journey WHERE journey_status <> 'On Time'"
    )
    refunds = engine.scalar("SELECT COUNT(*) FROM dbo.fact_journey WHERE refund_requested = 1")
    date_span = engine.query(
        "SELECT MIN([Date]), MAX([Date]), COUNT(*) FROM dbo.dim_date"
    )[0]

    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    for table, expected in EXPECTED.items():
        check(f"{table} rows = {expected:,}", counts[table] == expected, f"{counts[table]:,}")

    check(
        f"dim_date covers {EXPECTED_DIM_DATE_DAYS} days",
        date_span[2] == EXPECTED_DIM_DATE_DAYS,
        f"{date_span[0]} .. {date_span[1]}, {date_span[2]} days",
    )
    check(
        f"revenue = {EXPECTED_REVENUE:,.2f}",
        abs(revenue - EXPECTED_REVENUE) < 0.005,
        f"{revenue:,.2f}",
    )
    check(
        f"delayed + cancelled = {EXPECTED_AFFECTED:,}",
        affected == EXPECTED_AFFECTED,
        f"{affected:,} ({affected / max(counts['fact_journey'], 1) * 100:.2f}%)",
    )
    check(f"refund requests = {EXPECTED_REFUNDS:,}", refunds == EXPECTED_REFUNDS, f"{refunds:,}")

    orphan_stations = engine.scalar(
        "SELECT COUNT(*) FROM dbo.fact_journey f "
        "LEFT JOIN dbo.dim_station s ON s.station_key = f.dep_station_key "
        "WHERE s.station_key IS NULL"
    )
    check("every journey joins a departure station", orphan_stations == 0, f"{orphan_stations} orphans")

    failures = [c["check"] for c in checks if not c["ok"]]
    return {
        "staging": staging,
        "tables": counts,
        "revenue": revenue,
        "affected": affected,
        "refunds": refunds,
        "dim_date": {"min": str(date_span[0]), "max": str(date_span[1]), "days": date_span[2]},
        "checks": checks,
        "passed": not failures,
        "failures": failures,
    }


def totals(engine) -> dict:
    """The headline numbers, read back from the database, for the manifest."""
    return {
        "tables": {
            "fact_journey": engine.scalar("SELECT COUNT(*) FROM dbo.fact_journey"),
            "dim_station": engine.scalar("SELECT COUNT(*) FROM dbo.dim_station"),
            "dim_date": engine.scalar("SELECT COUNT(*) FROM dbo.dim_date"),
            "fact_weather_daily": engine.scalar("SELECT COUNT(*) FROM dbo.fact_weather_daily"),
            "station_nearby_places": engine.scalar("SELECT COUNT(*) FROM dbo.station_nearby_places"),
        },
        "revenue": float(engine.scalar("SELECT SUM(price) FROM dbo.fact_journey") or 0),
        "affected": engine.scalar("SELECT COUNT(*) FROM dbo.fact_journey WHERE journey_status <> 'On Time'"),
        "dim_date": {
            "min": str(engine.scalar("SELECT MIN([Date]) FROM dbo.dim_date")),
            "max": str(engine.scalar("SELECT MAX([Date]) FROM dbo.dim_date")),
            "days": engine.scalar("SELECT COUNT(*) FROM dbo.dim_date"),
        },
    }
