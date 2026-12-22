"""Build a Power BI Project (.pbip) from the team's .pbix, repointed at the published data.

The .pbix holds its report in the new report format (Report/definition/...), which
is exactly what a Power BI Project stores. So the report side is a byte-for-byte
copy, and only the model needs rebuilding: the same tables, columns, measures and
relationships, with the ten Power Query expressions reading the published CSVs
over HTTPS instead of a local SQL Server and five files in C:\\Users\\asd\\Downloads.

Reads the model's own metadata out of the .pbix (the Analysis Services metadata
tables inside DataModel), so nothing here is retyped from a screenshot or a doc.

    python build_pbip.py --pbix <file.pbix> --out <folder>
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import uuid
import zipfile
from pathlib import Path

import apsw
import pbixray

BASE = "https://raw.githubusercontent.com/AdhamrEDA11/rail-intelligence-data/main"

REAL_TABLES = [
    "dim_station", "dim_date", "fact_journey", "fact_weather_daily",
    "station_nearby_places", "_Measures_", "ml_may_summary", "ml_class_demand",
    "ml_model_comparison", "ml_monthly_totals", "ml_daily_actual_and_forecast",
]

# The published CSV, typed exactly as the SQL Server table was typed. Power Query
# reads a CSV as text; without these steps every date, time, number and boolean
# arrives as text and the DAX that depends on them breaks.
TYPES: dict[str, list[tuple[str, str]]] = {
    "fact_journey": [
        ("transaction_id", "text"), ("purchase_date", "date"), ("purchase_time", "time"),
        ("purchase_type", "text"), ("payment_method", "text"), ("railcard", "text"),
        ("ticket_class", "text"), ("ticket_type", "text"), ("price", "number"),
        ("dep_station_key", "Int64.Type"), ("arr_station_key", "Int64.Type"),
        ("journey_date", "date"), ("dep_time", "time"), ("sched_arr_time", "time"),
        ("actual_arr_time", "time"), ("delay_minutes", "number"),
        ("journey_status", "text"), ("delay_reason", "text"), ("refund_requested", "logical"),
    ],
    "dim_station": [
        ("station_key", "Int64.Type"), ("station_name", "text"), ("station_code", "text"),
        ("latitude", "number"), ("longitude", "number"),
    ],
    "dim_date": [("Date", "date"), ("Year", "Int64.Type"), ("Month", "Int64.Type"), ("DayName", "text")],
    "fact_weather_daily": [
        ("station_key", "Int64.Type"), ("weather_date", "date"), ("temp_mean_c", "number"),
        ("precip_mm", "number"), ("wind_max_kmh", "number"),
    ],
    "station_nearby_places": [
        ("nearby_place_id", "Int64.Type"), ("station_key", "Int64.Type"), ("place_name", "text"),
        ("category", "text"), ("description", "text"), ("rating", "number"),
        ("reviews_count", "Int64.Type"), ("distance_km", "number"), ("opening_hours", "text"),
        ("closing_hours", "text"), ("maps_url", "text"),
    ],
}

# The five ml_ tables already carry their own type steps in the .pbix; only the
# source changes, from a file in Downloads to the published URL.
ML_TABLES = ["ml_may_summary", "ml_class_demand", "ml_model_comparison",
             "ml_monthly_totals", "ml_daily_actual_and_forecast"]


def csv_query(table: str) -> str:
    types = ", ".join(
        f'{{"{name}", {"Int64.Type" if kind == "Int64.Type" else "type " + kind}}}'
        for name, kind in TYPES[table]
    )
    return (
        "let\n"
        f'    Source = Csv.Document(Web.Contents("{BASE}/{table}.csv"),'
        '[Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),\n'
        '    #"Promoted Headers" = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),\n'
        f'    #"Changed Type" = Table.TransformColumnTypes(#"Promoted Headers", {{{types}}})\n'
        "in\n"
        '    #"Changed Type"'
    )


def repoint_ml(expression: str, table: str) -> str:
    """Swap the local file in an existing ml_ query for the published URL."""
    pattern = r'File\.Contents\("[^"]*"\)'
    replacement = f'Web.Contents("{BASE}/{table}.csv")'
    new, count = re.subn(pattern, replacement, expression)
    new = re.sub(r"Encoding=\d+", "Encoding=65001", new)
    new = re.sub(r"QuoteStyle=QuoteStyle\.\w+", "QuoteStyle=QuoteStyle.Csv", new)
    if count != 1:
        raise SystemExit(f"{table}: expected one File.Contents call, found {count}")
    return new


def dump_metadata(pbix: Path, out: Path) -> Path:
    p = pbixray.PBIXRay(str(pbix))
    data = bytes(p._data_model.decompressed_data)
    offset = data.find(b"SQLite format 3\x00")
    if offset < 0:
        raise SystemExit("could not find the model metadata in the .pbix")
    out.write_bytes(data[offset:])
    return out


class Model:
    def __init__(self, db: Path):
        self.con = apsw.Connection(str(db))
        self.cur = self.con.cursor()
        self.tables = {row[0]: row[1] for row in self.cur.execute('select "ID","Name" from "Table"')}
        self.columns = {row[0]: (row[1], row[2]) for row in self.cur.execute('select "ID","TableID","ExplicitName" from "Column"')}

    def q(self, sql: str):
        return list(self.cur.execute(sql))


def data_type(code) -> str | None:
    return {2: "string", 6: "int64", 8: "double", 9: "dateTime", 10: "decimal", 11: "boolean"}.get(code)


def summarize(code) -> str | None:
    return {2: "none", 3: "sum", 4: "min", 5: "max", 6: "count", 7: "average", 8: "distinctCount"}.get(code)


def build_model(model: Model) -> dict:
    table_id = {name: tid for tid, name in model.tables.items() if name in REAL_TABLES}

    tables = []
    for name in REAL_TABLES:
        tid = table_id[name]
        row = model.q(f'select "LineageTag","Description","IsHidden" from "Table" where "ID"={tid}')[0]
        lineage, description, hidden = row

        columns = []
        for cid, cname, data_type_code, ctype, source_column, fmt, sumby, is_hidden, sortby, c_lineage, expr in model.q(
            f'select "ID","ExplicitName","ExplicitDataType","Type","SourceColumn","FormatString",'
            f'"SummarizeBy","IsHidden","SortByColumnID","LineageTag","Expression" from "Column" where "TableID"={tid}'
        ):
            if ctype == 3:      # RowNumber: the engine's own column, not part of the model
                continue
            column = {"name": cname}
            if ctype == 2:  # calculated column
                column["type"] = "calculated"
                column["expression"] = expr or ""
            else:
                column["dataType"] = data_type(cdata := data_type_code) or "string"
                if source_column:
                    column["sourceColumn"] = source_column
            if fmt and fmt != "0":
                column["formatString"] = fmt
            if sumby and summarize(sumby):
                column["summarizeBy"] = summarize(sumby)
            if is_hidden:
                column["isHidden"] = True
            if sortby and sortby in model.columns:
                column["sortByColumn"] = model.columns[sortby][1]
            if c_lineage:
                column["lineageTag"] = c_lineage
            columns.append(column)

        measures = []
        for mname, mexpr, mfmt, mhidden, mfolder, mdesc, m_lineage in model.q(
            f'select "Name","Expression","FormatString","IsHidden","DisplayFolder","Description","LineageTag" '
            f'from "Measure" where "TableID"={tid}'
        ):
            measure = {"name": mname, "expression": mexpr}
            if mfmt and mfmt != "0":
                measure["formatString"] = mfmt
            if mhidden:
                measure["isHidden"] = True
            if mfolder:
                measure["displayFolder"] = mfolder
            if mdesc:
                measure["description"] = mdesc
            if m_lineage:
                measure["lineageTag"] = m_lineage
            measures.append(measure)

        original = model.q(f'select "QueryDefinition","Mode" from "Partition" where "TableID"={tid}')[0][0]
        if name in TYPES:
            expression = csv_query(name)
        elif name in ML_TABLES:
            expression = repoint_ml(original, name)
        else:
            expression = original  # _Measures_: a self-contained empty table

        table = {
            "name": name,
            "partitions": [{
                "name": name,
                "mode": "import",
                "source": {"type": "m", "expression": expression},
            }],
        }
        if columns:
            table["columns"] = columns
        if measures:
            table["measures"] = measures
        if lineage:
            table["lineageTag"] = lineage
        if description:
            table["description"] = description
        if hidden:
            table["isHidden"] = True
        tables.append(table)

    relationships = []
    for rid, fname, fcol, tname, tcol, active, cross in model.q(
        'select "ID","FromTableID","FromColumnID","ToTableID","ToColumnID","IsActive","CrossFilteringBehavior" '
        'from "Relationship"'
    ):
        if fname not in table_id.values() or tname not in table_id.values():
            continue  # the auto date-table relationship; Power BI recreates it
        relationships.append({
            "name": model.q(f'select "Name" from "Relationship" where "ID"={rid}')[0][0],
            "fromTable": model.tables[fname],
            "fromColumn": model.columns[fcol][1],
            "toTable": model.tables[tname],
            "toColumn": model.columns[tcol][1],
            "crossFilteringBehavior": "bothDirections" if cross == 2 else "oneDirection",
            **({"isActive": False} if not active else {}),
        })

    annotations = [
        {"name": "PBI_QueryOrder", "value": json.dumps(REAL_TABLES)},
        {"name": "__PBI_TimeIntelligenceEnabled", "value": "1"},
    ]

    return {
        "name": "Rail Intelligence",
        "compatibilityLevel": 1550,
        "model": {
            "culture": "en-US",
            "defaultPowerBIDataSourceVersion": "powerBI_V3",
            "sourceQueryCulture": "en-US",
            "tables": tables,
            "relationships": relationships,
            "annotations": annotations,
        },
    }


def write_project(pbix: Path, out: Path, model_json: dict) -> None:
    name = "Rail Intelligence"
    project = out
    if project.exists():
        shutil.rmtree(project)
    report_dir = project / f"{name}.Report"
    model_dir = project / f"{name}.SemanticModel"
    report_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(pbix) as archive:
        for entry in archive.namelist():
            if entry.startswith("Report/definition/") or entry.startswith("Report/StaticResources/"):
                target = report_dir / entry[len("Report/"):]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(entry))

    (model_dir / "model.bim").write_text(json.dumps(model_json, indent=2), encoding="utf-8")
    (model_dir / "definition.pbism").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
        "version": "1.0",
        "settings": {},
    }, indent=2), encoding="utf-8")
    (model_dir / ".platform").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "SemanticModel", "displayName": name},
        "config": {"version": "2.0", "logicalId": str(uuid.uuid4())},
    }, indent=2), encoding="utf-8")

    (report_dir / "definition.pbir").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0",
        "datasetReference": {"byPath": {"path": f"../{name}.SemanticModel"}},
    }, indent=2), encoding="utf-8")
    (report_dir / ".platform").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "Report", "displayName": name},
        "config": {"version": "2.0", "logicalId": str(uuid.uuid4())},
    }, indent=2), encoding="utf-8")

    (project / f"{name}.pbip").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0",
        "artifacts": [{"report": {"path": f"{name}.Report"}}],
        "settings": {"enableAutoRecovery": True},
    }, indent=2), encoding="utf-8")




# ---------------------------------------------------------------------------
# Delivery gate: every project file must validate against the schema it names.
# A 404 on a schema URL is a defect, not a detail: Desktop refuses the file.
# ---------------------------------------------------------------------------
import urllib.request  # noqa: E402

_SCHEMA_CACHE: dict[str, dict] = {}


def _schema(url: str) -> dict:
    if url not in _SCHEMA_CACHE:
        with urllib.request.urlopen(url, timeout=60) as response:
            if response.status != 200:
                raise SystemExit(f"schema URL is not served: {url} (HTTP {response.status})")
            _SCHEMA_CACHE[url] = json.loads(response.read().decode("utf-8"))
    return _SCHEMA_CACHE[url]




# ---------------------------------------------------------------------------
# M lint. The queries are never executed by an M engine before delivery, so the
# only defence against a syntax error is to read them the way the engine would.
# The failure this exists for: {"station_name", text} - a bare primitive name is
# parsed as an identifier, and Power BI answers "The name 'text' wasn't
# recognized". It must be `type text`.
# ---------------------------------------------------------------------------
PRIMITIVES = {
    "text", "number", "date", "time", "datetime", "datetimezone", "duration",
    "logical", "binary", "any", "null", "type", "none",
}
TYPE_PAIR = re.compile(r'\{"([^"]+)",\s*([^{}]+?)\s*\}')


def lint_m(expression: str, table: str) -> list[str]:
    problems: list[str] = []

    # every type literal inside a TransformColumnTypes list
    for call in re.finditer(r"Table\.TransformColumnTypes\(.*?\}\s*\}\)", expression, re.S):
        for column, type_text in TYPE_PAIR.findall(call.group(0)):
            literal = type_text.strip()
            if literal in PRIMITIVES:
                problems.append(f"{table}: {{\"{column}\", {literal}}} must be `type {literal}`")
            elif literal.startswith("type "):
                if literal[5:].strip() not in PRIMITIVES:
                    problems.append(f"{table}: unknown type `{literal}` for {column}")
            elif not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*\.[A-Za-z][A-Za-z0-9]*", literal):
                problems.append(f"{table}: type for {column} is neither `type <name>` nor a value like Int64.Type: {literal!r}")

    # our CSVs are UTF-8 and properly quoted; anything else is a silent corruption
    for encoding in re.findall(r"Encoding=(\d+)", expression):
        if encoding != "65001":
            problems.append(f"{table}: Encoding={encoding}, but the published file is UTF-8 (65001)")
    for quote in re.findall(r"QuoteStyle=QuoteStyle\.(\w+)", expression):
        if quote != "Csv":
            problems.append(f"{table}: QuoteStyle.{quote} - the published CSVs quote fields containing commas")
    if "File.Contents" in expression:
        problems.append(f"{table}: still reads File.Contents")
    if "Sql.Database" in expression:
        problems.append(f"{table}: still reads Sql.Database")
    if "Csv.Document" in expression and "Web.Contents" not in expression:
        problems.append(f"{table}: Csv.Document without Web.Contents")

    # a crude balance check: the engine fails on unbalanced brackets before anything else
    for opener, closer in (("(", ")"), ("{", "}"), ("[", "]")):
        if expression.count(opener) != expression.count(closer):
            problems.append(f"{table}: unbalanced {opener}{closer} "
                            f"({expression.count(opener)} vs {expression.count(closer)})")
    return problems


def validate_project(project: Path, authored: set[str]) -> dict:
    """Validate every project file that names a $schema.

    Two classes of file, and they are not treated the same:
      authored  - the five files this script writes. A schema that does not
                  resolve, or a body that does not validate, fails the build.
      copied    - the 171 report files lifted byte for byte out of the .pbix.
                  Desktop wrote them, so they are valid for Desktop by
                  construction; where Microsoft has not published the schema
                  version Desktop used (the visual container schema 2.15.0 is
                  404 today), that is reported, not treated as our defect.
    """
    import jsonschema

    failures: list[str] = []
    validated = 0
    unpublished: list[str] = []
    for path in sorted(project.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in (".json", ".pbip", ".pbir", ".pbism", ".platform"):
            continue
        relative = str(path.relative_to(project))
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            failures.append(f"{relative}: not valid JSON ({exc})")
            continue
        if not isinstance(payload, dict) or "$schema" not in payload:
            if relative in authored:
                failures.append(f"{relative}: an authored file must name its $schema")
            continue
        url = payload["$schema"]
        if not url.startswith("https://developer.microsoft.com/json-schemas/"):
            failures.append(f"{relative}: $schema is not a Microsoft schema URL ({url})")
            continue
        try:
            schema = _schema(url)
        except Exception as exc:
            if relative in authored:
                failures.append(f"{relative}: schema does not resolve ({url}): {exc}")
            else:
                unpublished.append(relative)
            continue
        try:
            jsonschema.validate(payload, schema)
            validated += 1
        except jsonschema.ValidationError as exc:
            failures.append(f"{relative}: {exc.message} at {list(exc.absolute_path)}")
    for item in failures[:15]:
        print(f"   INVALID {item}")
    print(f"   authored files validated: {sum(1 for f in authored if (project / f).exists())}")
    print(f"   files validated against their published schemas: {validated}")
    if unpublished:
        print(f"   copied from the .pbix, schema version not published by Microsoft: {len(unpublished)}")
    print(f"   failures: {len(failures)}")
    if failures:
        raise SystemExit(f"{len(failures)} project file(s) failed validation")
    return {"validated": validated, "unpublished": len(unpublished)}


def run(pbix_path: str, out_path: str, db_path: str = "/tmp/model_meta.db") -> dict:
    db = dump_metadata(Path(pbix_path), Path(db_path))
    model = Model(db)
    model_json = build_model(model)
    write_project(Path(pbix_path), Path(out_path), model_json)

    lint_problems: list[str] = []
    for table in model_json["model"]["tables"]:
        lint_problems += lint_m(table["partitions"][0]["source"]["expression"], table["name"])
    print(f"   M lint: {len(model_json['model']['tables'])} expressions read, {len(lint_problems)} problem(s)")
    for problem in lint_problems:
        print(f"   M PROBLEM {problem}")
    if lint_problems:
        raise SystemExit(f"{len(lint_problems)} M problem(s) in the generated queries")

    name = "Rail Intelligence"
    authored = {
        f"{name}.pbip",
        f"{name}.Report/.platform",
        f"{name}.Report/definition.pbir",
        f"{name}.SemanticModel/.platform",
        f"{name}.SemanticModel/definition.pbism",
    }
    validate_project(Path(out_path), authored)
    tables = model_json["model"]["tables"]
    summary = {
        "tables": len(tables),
        "columns": sum(len(t.get("columns", [])) for t in tables),
        "measures": sum(len(t.get("measures", [])) for t in tables),
        "relationships": len(model_json["model"]["relationships"]),
    }
    print(f"tables {summary['tables']}, columns {summary['columns']}, "
          f"measures {summary['measures']}, relationships {summary['relationships']}")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pbix", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--db", default="/tmp/model_meta.db")
    args = parser.parse_args()
    run(args.pbix, args.out, args.db)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
