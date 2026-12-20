# Railway Intelligence - reproducible data layer

One command takes a fresh checkout to a loaded, cleaned database and a clean CSV.
No SSMS, no Import Wizard, no hand copy, no hand export.

```bash
python -m rail_rebuild preflight    # says what this machine is missing, in one line
./run.sh                            # or run.bat in cmd.exe / PowerShell
```

The shipped target is SQL Server: the database the PBIX connects to. On a machine
with no SQL Server, the same SQL files and the same CSV comparison run on a local
DuckDB file:

```bash
./run.sh --engine duckdb
```

That is the run below, on a machine with no SQL Server:

```
    0.07s  create / open database     Railway_UK_Rebuild_Test (created)
    3.14s  raw loader                 31,653 rows into railway_raw
    0.05s  working copy               railway built from railway_raw, 31,653 rows
    0.01s  cleaning                   6 normalisation rules applied
    1.01s  CSV export                 31,653 rows -> Clean_Data/Railway_Cleaned.csv
                                       + 31,653 -> railway-companion/data/Railway_Cleaned.csv
                                       + 31,653 -> build/Railway_Cleaned_iso.csv
    0.04s  audit                      OK
------------------------------------------------------------------------------
  [PASS] row count preserved: 31,653 raw -> 31,653 clean
  [PASS] clean rows = 31,653 (snapshot): 31,653
  [PASS] no duplicate Transaction_ID: 0 duplicates
  [PASS] Edinburgh Waverley merged: 0 left, 383 rows say 'Edinburgh'
  [PASS] delay reasons are the clean set: No Delay, Signal Failure, Staffing, Technical Issue, Traffic, Weather
  [PASS] 'No Delay' filled for on-time rows: 27,481
  [PASS] missing actual arrival belongs to cancelled journeys: 1,880 null, all Cancelled
  [PASS] derived date columns duplicate their source: 0 rows differ, 0 null
  [PASS] price range: min 1, max 267, avg 23.44
  [PASS] Clean_Data/Railway_Cleaned.csv is byte-identical to the committed one: 6,672,521 bytes
  [PASS] railway-companion/data/Railway_Cleaned.csv is byte-identical to the committed one: 6,672,521 bytes
  [PASS] CSV sha256 matches the pinned snapshot hash: 361ba151...6ae2d7a4
  [PASS] the two CSV copies are identical: 6,672,521 bytes each
------------------------------------------------------------------------------
  sha256 361ba151713b4ef7110b91c294f824e6a34b90a17d4a6afda16e329c6ae2d7a4  Clean_Data/Railway_Cleaned.csv
  sha256 361ba151713b4ef7110b91c294f824e6a34b90a17d4a6afda16e329c6ae2d7a4  railway-companion/data/Railway_Cleaned.csv
------------------------------------------------------------------------------
  REBUILD OK in 4.32s  ->  build/audit.json
==============================================================================
```

## Proof on a real runner (CI)

The acceptance proof is a GitHub Actions workflow,
`.github/workflows/rebuild.yml`. It starts SQL Server 2022 in a service
container, installs the ODBC driver, runs the pipeline's own SQL files against it
end to end, and then runs `scripts/verify_acceptance.py`, which fails the job if
anything drifted:

- `build/audit.json` says the run passed, and it ran all 13 checks, all green
- `railway_raw` and `railway` both hold 31,653 rows, counted with a fresh query
  rather than read from the pipeline's own report
- both CSVs hash to the value pinned in `config/pipeline.toml`
- `git diff --exit-code` on the two CSVs, so a run that changes a single byte of
  the committed files is red

No secrets and nothing to pay for: the database is a throwaway container and the
`sa` password in the workflow is local to it.

## Optional: running it on a machine that may be offline

This is a convenience, not the acceptance. Nothing in this bundle downloads
anything, and `python -m rail_rebuild preflight` says what the machine is
missing.

Nothing in this pipeline downloads anything. Two things must already be on the
machine, and the preflight checks both:

```bash
python -m rail_rebuild preflight
```

It checks Python, the config, the raw file and its row count, the output folders,
and on the SQL Server target the ODBC driver, the server and the target database.
Every line is PASS or FAIL, and if anything fails it ends with one sentence
naming what is missing and what to do about it. `./run.sh` runs the same checks
first and stops there, so a bad first run costs one line, not a stack trace.

If `pyodbc` is missing, the wheels ship with the repository:

```bat
install_offline.bat
```

That runs `pip install --no-index --find-links vendor\wheels pyodbc tomli`, with
no network access. `vendor/wheels` carries `pyodbc` for Python 3.10, 3.11, 3.12
and 3.13 on Windows x64, plus `tomli` for Python before 3.11.

The ODBC driver itself cannot ship with the repository; the preflight prints the
Microsoft download link if it is missing.

## The test database, not the project database

The rebuild writes into `Railway_UK_Rebuild_Test`, not `Railway_UK`. The config
says so in one line:

```toml
[database]
target     = "Railway_UK_Rebuild_Test"
production = "Railway_UK"
```

Promoting is that one line. Until then, the engine refuses to create, drop or
write into `Railway_UK` at all: the run stops with one sentence unless
`--allow-production` is passed explicitly. `--fresh` on SQL Server drops the
target database, and the guard covers that too.

## What the command does

| # | step | where it lives | what it replaces |
|---|------|----------------|------------------|
| 1 | preflight | `rail_rebuild/preflight.py` | a first run that failed with a stack trace |
| 2 | create / open the database | `rail_rebuild/engine.py` | `create database Railway_UK` typed into SSMS, which failed on a re-run |
| 3 | raw loader | `rail_rebuild/loader.py`, `sql/01_raw_schema.sql` | the SSMS *Import Flat File* wizard, which also silently renamed the headers and typed the columns |
| 4 | working copy | `sql/02_working_copy.sql` | a hand-written `SELECT ... INTO`, saved in no file |
| 5 | cleaning | `sql/03_clean.sql` | `SQLQuery1(railway_cleaning).sql` run by hand in SSMS |
| 6 | CSV export | `rail_rebuild/pipeline.py` | right-click *Save Results As* on a query grid |
| 7 | audit | `rail_rebuild/pipeline.py` | eyeballing the numbers |

Steps 3, 4 and 6 existed in no code at all before this.

Commands:

```bash
./run.sh                        # rebuild against the configured engine (run.bat on Windows)
./run.sh --fresh                # drop the test database first, then rebuild
./run.sh --engine duckdb        # same SQL, no server needed
python -m rail_rebuild preflight        # what is missing on this machine
python -m rail_rebuild audit            # re-run the checks only
python -m rail_rebuild export           # rewrite the CSVs from the database
python -m rail_rebuild profile          # the exploratory queries, change nothing
python3 tests/test_transforms.py        # typing and formatting rules
python3 tests/test_sqlserver_engine.py  # SQL Server path, against a stand-in driver
python3 tests/test_guardrails.py        # the production guard and the preflight
python3 tests/test_ci_workflow.py       # the CI workflow and the acceptance gate
python3 scripts/verify_acceptance.py    # the acceptance gate, on the current database
```

## Acceptance

The workflow is the acceptance; the same numbers hold on any machine. A run is
accepted when it shows:

| what | expected |
|------|----------|
| preflight | every line PASS |
| CI job | green, on `ubuntu-latest` with SQL Server 2022 |
| `railway_raw` rows | 31,653 |
| `railway` rows | 31,653 |
| audit checks | 13 of 13 PASS |
| sha256 of `Clean_Data/Railway_Cleaned.csv` | `361ba151713b4ef7110b91c294f824e6a34b90a17d4a6afda16e329c6ae2d7a4` |
| sha256 of `railway-companion/data/Railway_Cleaned.csv` | the same hash |
| size of each CSV | 6,672,521 bytes |

The hashes are printed at the end of the run and written to `build/audit.json`.
The expected hash is pinned in `config/pipeline.toml` as
`[audit] expected_csv_sha256`, so a CSV that drifts fails the run instead of
passing quietly. Update that line deliberately when the data legitimately
changes.

To check a run by hand on SQL Server:

```sql
SELECT COUNT(*) FROM Railway_UK_Rebuild_Test.dbo.railway_raw;  -- 31653
SELECT COUNT(*) FROM Railway_UK_Rebuild_Test.dbo.railway;      -- 31653
```

and, in PowerShell:

```powershell
Get-FileHash Clean_Data\Railway_Cleaned.csv -Algorithm SHA256
```

## Engines

`config/pipeline.toml` ships `engine = "sqlserver"`: `.\SQLEXPRESS` through
`pyodbc` and `ODBC Driver 17 for SQL Server`. `--engine duckdb` is a local
harness, one file, no server, no driver.

The SQL files are T-SQL and both engines run them. There is exactly one dialect
difference, handled in one place (`rail_rebuild/engine.py`): T-SQL `BIT` is SQL
Server's boolean, while DuckDB's `BIT` is a bit-string type, so the harness
rewrites that one type name to `BOOLEAN`. The six `UPDATE` statements and every
audit query are identical on both.

The DuckDB run above is real. The SQL Server path has not been executed here,
because this environment has no SQL Server and no ODBC driver;
`tests/test_sqlserver_engine.py` drives it through a stand-in `pyodbc` and checks
the connection string, the idempotent create-database, the pass-through of the
shipped SQL, the bulk insert and the `--fresh` drop. That proves the wiring, not
that SQL Server accepts the statements. The first Windows run is the real test.

## Configuration

Everything lives in `config/pipeline.toml`: the raw file, both output CSVs, the
enrichment outputs, the target and project database names, the expected row count
and CSV hash, and the SQL Server connection. No drive letter and no server name is
hard-coded anywhere.

Credentials never live in the repository: leave `user` and `password` empty for
Windows authentication, or export `RAILWAY_DB_USER` and `RAILWAY_DB_PASSWORD`.

The three enrichment scripts (`fetch_weather_open_meteo.py`,
`fetch_stations_open_meteo.py`, `scrap_nearby_places.py`) read the same file
through `Python_Scripts/config_loader.py`. Their `D:\Depi\...` paths and their own
connection strings are gone; `scrap_nearby_places.py` also wrote
`uk_stations_nearby_places_final.csv` into whatever directory it was run from and
now writes `Clean_Data/uk_stations_nearby_places.csv`, the name the repo and the
notebooks use.

## The 14.2% figure

14.2% is the legacy baseline the PBIX and five documents carry, and its method is
unrecorded. Nothing in this pipeline recomputes it, tunes anything towards it, or
reports it as a result. The baselines the committed code actually produces are
named by method in [docs/baselines.md](docs/baselines.md): Moving Average 22.23%,
Seasonal Naive 28.95%, against the best model's 11.00%.

## Decisions that were implicit before, and are explicit now

- **The two extra date columns.** `Journey_Date_Clean` and `Purchase_Date_Clean`
  are exact copies of `Date_of_Journey` and `Date_of_Purchase` on all 31,653 rows,
  and nothing in the repository reads them. They are kept rather than dropped so
  the CSV keeps the 20 columns Power BI already points at, and the audit asserts
  they stay equal to their source.
- **`Refund_Request` is a boolean.** The file stores `Yes`/`No`; the clean table
  stores a boolean (`BIT` on SQL Server), and the export writes `TRUE`/`FALSE` as
  the committed CSV does.
- **The CSV keeps its old shape on purpose.** M/D/YYYY dates, 12-hour times with
  AM/PM, a UTF-8 BOM and CRLF line endings. That is what Excel wrote and what
  Power BI and `pd.read_csv` already parse. `build/Railway_Cleaned_iso.csv` is the
  same data in ISO dates, 24-hour times and LF, for anything new.
- **Row order is explicit.** `railway_raw.source_row` records the raw file's order
  and the export orders by it, so the CSV comes out in the same order on either
  engine instead of depending on physical table order.
- **`Railcard = 'None'` is a string, not a NULL.** 20,918 rows carry it as text.
  The loader does not turn it into a missing value, because the original data does
  not distinguish the two.

## Still manual (not in this phase)

- The PBIX refresh. `Dashboard/Rail_Intelligence_Dashboard.pbix` still needs Power
  BI Desktop and a human to press refresh, and its `ml_*` tables are produced by
  nothing in the repository.
- The notebooks. `railway-companion/01_forecasting.ipynb` and
  `02_recommender.ipynb` are still run by hand, though they now read a CSV the
  pipeline writes rather than a stale copy.
- Running the three enrichment scripts. They read the config now, but they still
  call live APIs and a browser, and the pipeline does not chain them yet.

## Layout

```
.github/workflows/rebuild.yml   the CI proof: SQL Server in the runner, then the gate
scripts/verify_acceptance.py    the gate itself: counts, checks, hashes
scripts/wait_for_sqlserver.py   waits for the container before the run
config/pipeline.toml        every path, database and connection setting
run.sh / run.bat            the one command (bash, and cmd.exe or PowerShell)
install_offline.bat         offline wheel install for Windows
vendor/wheels/              pyodbc (3.10-3.13, win_amd64) and tomli
sql/01_raw_schema.sql       raw landing table (was the Import Wizard)
sql/02_working_copy.sql     railway, with the silent type decisions written down
sql/03_clean.sql            the six normalisation rules from SQLQuery1
sql/99_profiling.sql        the exploratory queries, kept but not run by the build
rail_rebuild/               preflight, engines, loader, export, audit, CLI
Python_Scripts/config_loader.py   the same config for the enrichment scripts
tests/                      the rules, the SQL Server path, the guardrails, the workflow
docs/baselines.md           the 14.2% figure and what the code really produces
docs/rebuild-log.md         the evidence for this phase
build/                      database file, audit.json, ISO copy (git-ignored)
```

The original files are untouched: `SQL/`, the PBIX, the notebooks and the site are
exactly as committed. Nothing here is pushed anywhere.
