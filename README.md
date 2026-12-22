# Railway Intelligence: the automated pipeline

Everything behind the dashboard runs on its own, on a schedule, in the cloud.
The only thing that stays on a laptop is the Power BI report, and its only manual
step is a refresh.

```
GitHub Actions (daily 03:00 UTC, or Run workflow)
  fetch the pinned inputs  ->  SQL Server 2022 in the runner
  raw  ->  railway  ->  six cleaning rules  ->  star schema
  both notebooks  ->  five ml_ tables
  publish ten CSVs + manifest  ->  AdhamrEDA11/rail-intelligence-data
  verify the published files over HTTPS
```

The report reads those ten CSVs by URL. Nothing has to be installed, signed in or
configured on the machine that opens it.

- Pipeline: https://github.com/AdhamrEDA11/rail-intelligence-rebuild/actions
- Published data: https://github.com/AdhamrEDA11/rail-intelligence-data
- The report: a Power BI Project, built by `scripts/build_pbip.py` from the team's
  `.pbix`. See "The report" below.

## What each step replaces

| step | file | what it replaces |
|------|------|------------------|
| fetch the inputs | `scripts/fetch_sources.py`, `config/sources.toml` | files copied by hand from a `D:\Depi\...` folder |
| raw load | `rail_rebuild/loader.py`, `sql/01_raw_schema.sql` | the SSMS Import Flat File wizard |
| working copy | `sql/02_working_copy.sql` | a `SELECT ... INTO` saved in no file |
| cleaning | `sql/03_clean.sql` | `SQLQuery1(railway_cleaning).sql` run by hand in SSMS |
| model | `sql/04_model.sql`, `rail_rebuild/model.py` | `SQLQuery2(Model).sql` run statement by statement |
| enrichment tables | `rail_rebuild/enrich.py` | three CSVs imported through the wizard, with renamed columns |
| notebooks | `rail_rebuild/ml.py` | Jupyter, run by hand |
| ml_ tables | `rail_rebuild/ml.py` | five CSVs renamed by hand and saved to `C:\Users\asd\Downloads` |
| publish | `rail_rebuild/publish.py` | a Power BI refresh against a local SQL Server |
| report | `scripts/build_pbip.py` | a report whose sources were the laptop |

## What it asserts, and what fails the run

The run is green only if all of this holds. Nothing here is a printout for a
human to glance at.

- `railway_raw` and `railway` both hold 31,653 rows
- the exported CSV is byte-identical to the committed one
  (`sha256 361ba151...6ae2d7a4`, 6,672,521 bytes) and the two copies match
- `dim_station` 31, `fact_weather_daily` 3,751, `fact_journey` 31,653,
  `dim_date` 145 days, `station_nearby_places` 703
- revenue 741,921.00; delayed + cancelled 4,172 (13.18%); refunds 1,118; no
  journey without a station
- 121 actual days and 31 forecast days; actual tickets sum to 31,653
- every published file, fetched back over HTTPS, hashes to what the run recorded
- the raw dataset and the seven other inputs match their pinned sha256

## Running it by hand

```bash
python scripts/fetch_sources.py          # the pinned inputs
python -m rail_rebuild all               # the whole chain, no push
python -m rail_rebuild all --push        # and publish (needs the deploy key)
```

Individual steps: `rebuild`, `model`, `ml`, `publish`, `audit`, `profile`,
`preflight`. `--engine duckdb` runs the cleaning on a local file instead of SQL
Server, for a machine with no server.

Every path and setting lives in `config/pipeline.toml`; every external file and
its hash lives in `config/sources.toml`. Credentials never live in the
repository: the SQL Server password comes from the environment, and the only
secret in the workflow is the deploy key that publishes the data repository.

## The report

`Dashboard/Rail_Intelligence_Dashboard.pbix` is the team's report and is never
modified. `scripts/build_pbip.py` reads its model metadata and its report files
and writes a Power BI Project:

- the report is copied byte for byte (171 files: 8 pages, 150 visuals, the theme,
  the background images)
- the model is rebuilt from the .pbix's own metadata: 11 tables, 44 measures,
  6 relationships, the calculated columns and their sort-by columns
- the ten Power Query expressions read the published CSVs, with explicit type
  steps, because a CSV arrives as text

`scripts/verify_report.py` then proves the data path without Power BI Desktop:
it applies each query's own transformations to the published files, resolves
every DAX reference and every visual field binding, checks the project
structure, and checks that every relationship joins on a real key with no
orphans.

## Honest limits

- The report has not been opened in Power BI Desktop here; that is the one thing
  this environment cannot do. The data path, the references and the structure are
  verified; the rendering is not.
- The `.pbix` keeps its report in the new report format, so a `.pbit` template
  would mean rewriting the report. A project folder is delivered instead.
- The 14.2% baseline in the project's documents has no code behind it; the
  pipeline publishes the five models the notebooks actually produce. See
  `docs/baselines.md` and `docs/contradictions.md`.
- The enrichment CSVs are pinned inputs, not re-scraped: they cover a closed
  historical window and the scrapers need live sites.
