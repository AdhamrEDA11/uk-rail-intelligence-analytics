"""Raw loader: Raw_Data/railway.csv -> railway_raw.

Replaces the SSMS Import Wizard step, which existed in no code: the wizard is
what renamed the headers to snake_case, mapped empty strings to NULL and typed
the columns. source_row records the file's order, so the export can reproduce
the CSV row for row on any engine.
"""
from __future__ import annotations

import csv
from pathlib import Path

from . import transforms


class LoadError(RuntimeError):
    pass


def read_raw(path: Path) -> list[tuple]:
    """Read the raw CSV and return typed rows in file order."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        headers = [h.strip() for h in (reader.fieldnames or [])]
        expected = [raw for raw, _, _ in transforms.COLUMNS]
        if headers != expected:
            raise LoadError(
                "raw file headers changed.\n"
                f"  expected: {expected}\n"
                f"  found:    {headers}"
            )
        rows: list[tuple] = []
        for line_no, record in enumerate(reader, start=2):
            row = []
            for raw_name, _, kind in transforms.COLUMNS:
                value = record.get(raw_name) or ""
                try:
                    row.append(transforms.PARSERS[kind](value))
                except transforms.TransformError as exc:
                    raise LoadError(
                        f"{path.name} line {line_no}, {raw_name}: {exc}"
                    ) from exc
            row.append(line_no - 1)  # source_row: the file's own order
            rows.append(tuple(row))
    return rows


def load(engine, raw_csv: Path) -> int:
    rows = read_raw(raw_csv)
    return engine.insert_rows(
        "railway_raw", transforms.DB_COLUMNS + ["source_row"], rows
    )
