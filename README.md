# Railway Intelligence: the automated pipeline

Everything behind the dashboard runs on its own, on a schedule, in the cloud.
The only thing that stays on a laptop is the Power BI report, and its only manual
step is a refresh.

**[The dashboard, as a PDF](dashboard/Rail-Intelligence-Dashboard.pdf)** - the
report exported from the Power BI service, 8 pages, readable without Power BI.
The same folder holds the model source it runs on.

```
GitHub Actions, daily 01:00 UTC  (or Run workflow)
  notebook 01  pull the pinned inputs, verify their sha256
  notebook 02  raw -> railway_raw -> railway -> six cleaning rules -> clean CSV + audit
  notebook 03  staging tables -> star schema -> nine assertions
  notebook 04  the team's forecast: train Jan-Mar, test April, forecast May 2024
  notebook 05  the team's recommender: the companion site's data
  notebook 06  five ml_ tables -> ten exports -> manifest -> publish
  notebook 07  acceptance gate, published-file hashes, the report's data path
```

The report reads the published tables over HTTPS:

`https://raw.githubusercontent.com/AdhamrEDA11/rail-intelligence-data/main/<table>.csv`

- Pipeline: https://github.com/AdhamrEDA11/rail-intelligence-rebuild/actions
- Published data: https://github.com/AdhamrEDA11/rail-intelligence-data

## Folder map

```
README.md                     this file
requirements.txt              what the runner installs
.github/workflows/daily.yml   the schedule: the seven notebooks, in order
notebooks/                    the pipeline steps, numbered, with their outputs
  01_pull  02_clean_load  03_model  04_forecast  05_recommender  06_publish  07_verify
pipeline/                     the shared code the notebooks import
  config engine loader transforms enrich model ml publish preflight   the data layer
  rebuild.py                  the cleaning run itself
  fetch_sources.py            the pinned inputs and their hashes
  build_pbip.py               builds the Power BI Project from the .pbix
  verify_acceptance.py verify_published.py verify_report.py wait_for_sqlserver.py
sql/                          the project's own SQL, run as written
  01_raw_schema  02_working_copy  03_clean  04_model  99_profiling
config/                       pipeline.toml (paths, database, pins), sources.toml (inputs)
dashboard/                    the report as PDF, and the model source beside it
data/                         rebuilt every run, not committed
  exports/                    the clean CSV and the three enrichment files
  exports/forecast/           the forecast outputs
docs/                         contradictions.md, baselines.md, rebuild-log.md
railway-companion/            the team's two analysis notebooks, pinned inputs, kept as written
report/                       the delivered Power BI Project
tests/                        the transform rules, the engine, the guardrails, the workflow
```

## What it asserts, and what fails the run

Nothing below is a number printed for a human to glance at. Any failure stops the
job and the day is not published.

- `railway_raw` and `railway` both hold 31,653 rows
- the exported CSV hashes to the pinned snapshot value
  (`sha256 361ba151...6ae2d7a4`, 6,672,521 bytes); where a checkout still carries
  the snapshot copy, the run also compares the two files byte for byte, and where
  it does not, the pin is the gate and the check says so instead of passing quietly
- `dim_station` 31, `fact_weather_daily` 3,751, `fact_journey` 31,653,
  `dim_date` 145 days, `station_nearby_places` 703
- revenue 741,921.00; delayed + cancelled 4,172 (13.18%); refunds 1,118; no
  journey without a station
- 121 actual days and 31 forecast days; actual tickets sum to 31,653
- every published file, fetched back over HTTPS, hashes to what the run recorded
- every input matches the sha256 in `config/sources.toml`
- the report's ten queries applied to the published files: no conversion failure,
  no null introduced; every DAX reference and visual binding resolved; every
  relationship joined on a real key

## Running it locally

```bash
python -m pip install -r requirements.txt
python -m jupyter nbconvert --to notebook --execute --inplace notebooks/01_pull.ipynb
# ... and 02 through 07, in order
```

Or one step at a time in Jupyter. `--engine duckdb` on a machine with no SQL
Server runs the same SQL files against a local file:

```python
cfg = config.load().with_engine("duckdb")
```

Everything is configured in `config/pipeline.toml`. The inputs and their hashes
are in `config/sources.toml`. Credentials never live in the repository: the SQL
Server password comes from the environment, and the only secret in the workflow
is the deploy key that publishes the data repository.

## Honest limits

- The report has not been opened in Power BI Desktop here. Its data path,
  references, structure and schemas are verified; its rendering is not.
- The 14.2% baseline in the project's documents has no code behind it. The
  pipeline publishes the five models the notebooks actually produce; see
  `docs/baselines.md` and `docs/contradictions.md`.
- The enrichment files are pinned inputs, not re-scraped: they cover a closed
  historical window and the scrapers need live sites.
- `data/` is not committed. It is rebuilt every run; the Drive copy of the project
  carries the same files.
