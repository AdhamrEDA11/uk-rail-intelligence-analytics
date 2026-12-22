"""Load the three enrichment CSVs into staging tables.

In the original project these three tables arrived through the SSMS Import
Wizard, and the wizard's decisions were written down nowhere: it renamed
"Temperature_Mean (°C)" to Temperature_Mean_C, made every column a text column,
and matched empty cells to NULL. The model script depends on those names, so the
mapping is written here and asserted, not assumed.

The files themselves are outputs of the three scripts in Python_Scripts/
(Open-Meteo stations, Open-Meteo weather, nearby places). They cover a closed
historical window, so the pipeline takes them as pinned inputs instead of calling
the APIs on every run.
"""
from __future__ import annotations

import csv
from pathlib import Path

from config import Config


class EnrichError(RuntimeError):
    pass


# (table, csv path attribute, [(csv header, staging column)])
STAGING = {
    "Stations": [
        ("location_id", "location_id"),
        ("Station_Name", "Station_Name"),
        ("Station_ID", "Station_ID"),
        ("Longitude", "Longitude"),
        ("Latitude", "Latitude"),
    ],
    "Weather": [
        ("location_id", "location_id"),
        ("Date", "Date"),
        ("Temperature_Mean (°C)", "Temperature_Mean_C"),
        ("Precipitation_Sum (mm)", "Precipitation_Sum_mm"),
        ("Wind_Speed_Max (km/h)", "Wind_Speed_Max_km_h"),
    ],
    "uk_stations_nearby_places": [
        ("location_id", "location_id"),
        ("Station_Name", "Station_Name"),
        ("station_lat", "station_lat"),
        ("station_lon", "station_lon"),
        ("place_name", "place_name"),
        ("category", "category"),
        ("description", "description"),
        ("rating", "rating"),
        ("reviews_count", "reviews_count"),
        ("distance_km", "distance_km"),
        ("opening_hours", "opening_hours"),
        ("closing_hours", "closing_hours"),
        ("maps_url", "maps_url"),
    ],
}


def _read(path: Path, mapping: list[tuple[str, str]]) -> list[tuple]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        try:
            header = next(reader)
        except StopIteration:
            raise EnrichError(f"{path.name} is empty")
        header = [h.strip() for h in header]
        expected = [csv_name for csv_name, _ in mapping]
        if header != expected:
            raise EnrichError(
                f"{path.name} headers changed.\n  expected: {expected}\n  found:    {header}"
            )
        return [tuple(cell if cell != "" else None for cell in row) for row in reader if row]


def load(engine, cfg: Config) -> dict[str, int]:
    """Create and fill the three staging tables. Returns row counts."""
    sources = {
        "Stations": cfg.stations_csv,
        "Weather": cfg.weather_csv,
        "uk_stations_nearby_places": cfg.places_csv,
    }
    counts: dict[str, int] = {}
    for table, mapping in STAGING.items():
        path = sources[table]
        if not path.exists():
            raise EnrichError(f"{path} is missing: run pipeline/fetch_sources.py first")
        columns = [col for _, col in mapping]
        ddl = ", ".join(f"[{col}] VARCHAR(500) NULL" for col in columns)
        engine.execute(f"DROP TABLE IF EXISTS dbo.{table}")
        engine.execute(f"CREATE TABLE dbo.{table} ({ddl})")
        rows = _read(path, mapping)
        counts[table] = engine.insert_rows(f"dbo.{table}", columns, rows)
    return counts
