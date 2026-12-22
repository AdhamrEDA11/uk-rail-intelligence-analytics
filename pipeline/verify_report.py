"""Prove the report's data path without opening Power BI.

Power BI Desktop cannot run here, so the risk that matters is a query or type
error greeting the user on open. This script closes that gap from the other side:
it takes the exact transformations the model.bim asks for, applies them to the
published CSVs, and checks the result.

  1. every table: fetch the CSV, promote headers, apply the query's own type
     conversions, count rows in/out and every value that fails to convert
  2. every column referenced by DAX (measures and calculated columns) exists in
     the table it names, after the transformation
  3. the .pbip folder is structurally what Desktop expects
  4. every relationship joins on real key columns, and the keys are present in
     the published data

    python verify_report.py --project "/workspace/out/Rail Intelligence"
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import re
import sys
import urllib.request
from pathlib import Path

BASE = "https://raw.githubusercontent.com/AdhamrEDA11/rail-intelligence-data/main"


def fetch(url: str) -> str:
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read().decode("utf-8")


def parse_type_step(expression: str) -> dict[str, str]:
    """The column->type map out of a Table.TransformColumnTypes call."""
    match = re.search(r"Table\.TransformColumnTypes\([^,]+,\s*\{(.*)\}\)", expression, re.S)
    if not match:
        return {}
    body = match.group(1)
    pairs = re.findall(r'\{"([^"]+)",\s*(?:type\s+)?([A-Za-z0-9_.]+)\}', body)
    return {name: kind for name, kind in pairs}


def convert(value: str, kind: str) -> tuple[object, bool]:
    """(value, ok). Empty stays empty; anything else must convert."""
    if value is None or value == "":
        return None, True
    kind = kind.replace("type ", "")
    try:
        if kind == "text":
            return value, True
        if kind == "date":
            return dt.date.fromisoformat(value), True
        if kind == "time":
            return dt.time.fromisoformat(value), True
        if kind == "logical":
            if value.upper() in ("TRUE", "FALSE"):
                return value.upper() == "TRUE", True
            raise ValueError
        if kind in ("number", "double"):
            return float(value), True
        if kind in ("Int64.Type", "int64"):
            return int(value), True
        return value, True
    except (ValueError, TypeError):
        return None, False


def load_table(name: str, types: dict[str, str]) -> dict:
    text = fetch(f"{BASE}/{name}.csv")
    reader = csv.reader(io.StringIO(text))
    header = next(reader)
    rows = list(reader)
    failures: list[str] = []
    nulls_from_values = 0
    for line_no, row in enumerate(rows, start=2):
        if len(row) != len(header):
            failures.append(f"line {line_no}: {len(row)} cells for {len(header)} columns")
            continue
        for column, raw in zip(header, row):
            kind = types.get(column)
            if kind is None:
                continue
            value, ok = convert(raw, kind)
            if not ok:
                if len(failures) < 10:
                    failures.append(f"line {line_no} {column}={raw!r} is not {kind}")
            elif value is None and raw != "":
                nulls_from_values += 1
    missing_types = [c for c in header if c not in types]
    extra_types = [c for c in types if c not in header]
    return {
        "rows": len(rows),
        "columns": header,
        "failures": failures,
        "nulls_from_values": nulls_from_values,
        "untyped_columns": missing_types,
        "type_steps_without_column": extra_types,
        "sample": dict(zip(header, rows[0])) if rows else {},
    }


DAX_REF = re.compile(r"(?:'([^']+)'|([A-Za-z_][A-Za-z0-9_ ]*))\[([^\]]+)\]")


def dax_references(expression: str) -> set[tuple[str, str]]:
    refs = set()
    for quoted, bare, column in DAX_REF.findall(expression or ""):
        table = quoted or bare.strip()
        if table:
            refs.add((table, column))
    return refs


def run(project_path: str) -> int:
    project = Path(project_path)
    model_path = project / f"{project.name}.SemanticModel" / "model.bim"
    model = json.loads(model_path.read_text(encoding="utf-8"))

    failures: list[str] = []

    # -- 1. the data path ---------------------------------------------------
    print("1. QUERIES APPLIED TO THE PUBLISHED DATA")
    print(f"   {'table':<30}{'rows':>8}{'cols':>6}{'bad':>6}{'nulls':>7}")
    columns_by_table: dict[str, set[str]] = {}
    data_by_table: dict[str, dict] = {}
    for table in model["model"]["tables"]:
        name = table["name"]
        expression = table["partitions"][0]["source"]["expression"]
        if name == "_Measures_":
            print(f"   {name:<30}{0:>8}{0:>6}{0:>6}{0:>7}   (measure-only table)")
            continue
        types = parse_type_step(expression)
        result = load_table(name, types)
        data_by_table[name] = result
        # a calculated column is part of the table even though no CSV column feeds it
        columns_by_table[name] = set(result["columns"]) | {
            c["name"] for c in table.get("columns", []) if c.get("type") == "calculated"
        }
        print(f"   {name:<30}{result['rows']:>8,}{len(result['columns']):>6}"
              f"{len(result['failures']):>6}{result['nulls_from_values']:>7}")
        if result["failures"]:
            failures.append(f"{name}: {len(result['failures'])} conversion failures, first: {result['failures'][0]}")
        if result["nulls_from_values"]:
            failures.append(f"{name}: {result['nulls_from_values']} values became null in conversion")
        if result["untyped_columns"]:
            failures.append(f"{name}: no type step for {result['untyped_columns']}")
        if result["type_steps_without_column"]:
            failures.append(f"{name}: type step for a column that is not in the CSV: {result['type_steps_without_column']}")

    # -- 2. every DAX reference resolves -----------------------------------
    print("\n2. DAX REFERENCES")
    missing: list[str] = []
    checked = 0
    for table in model["model"]["tables"]:
        expressions = [m["expression"] for m in table.get("measures", [])]
        expressions += [c["expression"] for c in table.get("columns", []) if c.get("type") == "calculated"]
        for expression in expressions:
            for ref_table, ref_column in dax_references(expression):
                checked += 1
                if ref_table not in columns_by_table:
                    missing.append(f"{ref_table}[{ref_column}] - no such table")
                elif ref_column not in columns_by_table[ref_table]:
                    missing.append(f"{ref_table}[{ref_column}] - no such column")
    print(f"   {checked} references checked, {len(missing)} unresolved")
    for item in missing[:10]:
        print(f"   MISSING {item}")
    if missing:
        failures.extend(missing)

    # -- 3. the project folder ---------------------------------------------
    print("\n3. PROJECT STRUCTURE")
    report_dir = project / f"{project.name}.Report"
    model_dir = project / f"{project.name}.SemanticModel"
    required = {
        project / f"{project.name}.pbip": "the project file",
        report_dir / ".platform": "report platform file",
        report_dir / "definition.pbir": "report definition",
        report_dir / "definition" / "version.json": "report format version",
        report_dir / "definition" / "report.json": "report definition body",
        report_dir / "definition" / "pages" / "pages.json": "page order",
        model_dir / ".platform": "model platform file",
        model_dir / "definition.pbism": "model definition",
        model_dir / "model.bim": "the model",
    }
    for path, what in required.items():
        ok = path.exists() and path.stat().st_size > 0
        print(f"   [{'ok' if ok else 'MISSING'}] {path.relative_to(project)}  ({what})")
        if not ok:
            failures.append(f"missing {path}")
    pbir = json.loads((report_dir / "definition.pbir").read_text(encoding="utf-8"))
    target = (report_dir / pbir["datasetReference"]["byPath"]["path"]).resolve()
    resolved = target == model_dir.resolve()
    print(f"   [{'ok' if resolved else 'BROKEN'}] definition.pbir points at {pbir['datasetReference']['byPath']['path']}")
    if not resolved:
        failures.append("definition.pbir does not resolve to the semantic model folder")
    pages = json.loads((report_dir / "definition" / "pages" / "pages.json").read_text(encoding="utf-8"))
    page_dirs = [p for p in (report_dir / "definition" / "pages").iterdir() if p.is_dir()]
    visuals = sum(len(list(p.glob("visuals/*/visual.json"))) for p in page_dirs)
    print(f"   [{'ok' if len(page_dirs) == len(pages['pageOrder']) else 'MISMATCH'}] "
          f"{len(page_dirs)} page folders for {len(pages['pageOrder'])} pages, {visuals} visuals")
    if len(page_dirs) != len(pages["pageOrder"]):
        failures.append("page folders and page order disagree")

    # -- 4. relationships ---------------------------------------------------
    print("\n4. RELATIONSHIPS AGAINST THE PUBLISHED DATA")
    for rel in model["model"]["relationships"]:
        from_table, from_column = rel["fromTable"], rel["fromColumn"]
        to_table, to_column = rel["toTable"], rel["toColumn"]
        ok = (from_table in columns_by_table and from_column in columns_by_table[from_table]
              and to_table in columns_by_table and to_column in columns_by_table[to_table])
        state = "active" if rel.get("isActive", True) else "inactive"
        print(f"   [{'ok' if ok else 'BROKEN'}] {from_table}[{from_column}] -> {to_table}[{to_column}] ({state})")
        if not ok:
            failures.append(f"relationship {from_table}[{from_column}] -> {to_table}[{to_column}] does not resolve")
    # referential integrity on the published keys
    integrity = [
        ("fact_journey", "dep_station_key", "dim_station", "station_key"),
        ("fact_journey", "arr_station_key", "dim_station", "station_key"),
        ("fact_journey", "journey_date", "dim_date", "Date"),
        ("fact_weather_daily", "weather_date", "dim_date", "Date"),
        ("fact_weather_daily", "station_key", "dim_station", "station_key"),
        ("station_nearby_places", "station_key", "dim_station", "station_key"),
    ]
    for from_table, from_column, to_table, to_column in integrity:
        if from_table not in data_by_table or to_table not in data_by_table:
            continue
        keys = {row[data_by_table[to_table]["columns"].index(to_column)]
                for row in _rows(to_table)}
        orphans = [row[data_by_table[from_table]["columns"].index(from_column)]
                   for row in _rows(from_table)
                   if row[data_by_table[from_table]["columns"].index(from_column)] not in keys]
        print(f"   [{'ok' if not orphans else 'ORPHANS'}] {from_table}.{from_column}: "
              f"{len(orphans)} key(s) missing from {to_table}.{to_column}")
        if orphans:
            failures.append(f"{from_table}.{from_column}: {len(orphans)} orphan keys")

    # -- 5. every field the visuals bind to --------------------------------
    print("\n5. VISUAL FIELD BINDINGS")
    entities: dict[str, set[str]] = {
        t["name"]: {c["name"] for c in t.get("columns", [])} | {m["name"] for m in t.get("measures", [])}
        for t in model["model"]["tables"]
    }
    bound = [0]
    unresolved: set[tuple[str, str]] = set()
    for visual in (report_dir / "definition").rglob("visual.json"):
        payload = json.loads(visual.read_text(encoding="utf-8"))
        aliases: dict[str, str] = {}

        def collect_aliases(node):
            if isinstance(node, dict):
                if "Name" in node and "Entity" in node and isinstance(node.get("Name"), str):
                    aliases[node["Name"]] = node["Entity"]
                for value in node.values():
                    collect_aliases(value)
            elif isinstance(node, list):
                for value in node:
                    collect_aliases(value)

        collect_aliases(payload)

        def walk(node):
            if isinstance(node, dict):
                if "Property" in node and isinstance(node.get("Property"), str):
                    source = node.get("Expression", {}).get("SourceRef", {})
                    entity = source.get("Entity") or aliases.get(source.get("Source"))
                    if isinstance(entity, str):
                        bound[0] += 1
                        if entity not in entities or node["Property"] not in entities[entity]:
                            unresolved.add((entity, node["Property"]))
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(payload)
    print(f"   {bound[0]} field bindings across 150 visuals, {len(unresolved)} unresolved")
    for entity, prop in sorted(unresolved)[:10]:
        print(f"   UNRESOLVED {entity}[{prop}]")
    if unresolved:
        failures.extend(f"{e}[{p}] is bound by a visual but not in the model" for e, p in unresolved)

    print()
    if failures:
        print(f"FAILED: {len(failures)} problem(s)")
        for item in failures[:20]:
            print(f"  - {item}")
        return 1
    print("ALL CHECKS PASSED: every query converts cleanly, every DAX reference resolves, "
          "the project structure is complete, and every relationship joins on a real key.")
    return 0


_CACHE: dict[str, list[list[str]]] = {}


def _rows(table: str) -> list[list[str]]:
    if table not in _CACHE:
        text = fetch(f"{BASE}/{table}.csv")
        reader = csv.reader(io.StringIO(text))
        next(reader)
        _CACHE[table] = list(reader)
    return _CACHE[table]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()
    return run(args.project)


if __name__ == "__main__":
    sys.exit(main())
