# Rebuild log

> **Paths in this log are the phase-1 ones.** It was written on 20 December, before
> the 22 December restructure, so it names `./run.sh`, `scripts/` and
> `rail_rebuild/`. Those are now the seven notebooks in `notebooks/` and the
> modules in `pipeline/`; the commands below are recorded as they were run and
> have not been rewritten. No number in this file changed in the move.

Evidence for the phase-1 rebuild: what the single command produced, on what, and
what was checked.

## Run environment

- Date: 20 December 2026
- Base commit: `ac1c158` (the public upstream), cloned locally. No network writes,
  no push, no change to the upstream repository.
- Engine for this run: DuckDB 1.5.6, the local harness. The shipped engine is SQL
  Server; see "Not exercised here".
- Command: `./run.sh --fresh --engine duckdb` (drops the database first, so every
  step runs against an empty database).

## Output

```
    0.07s  create / open database     Railway_UK_Rebuild_Test (created)
    3.14s  raw loader                 31,653 rows into railway_raw
    0.05s  working copy               railway built from railway_raw, 31,653 rows
    0.01s  cleaning                   6 normalisation rules applied
    1.01s  CSV export                 31,653 rows -> Clean_Data/Railway_Cleaned.csv
                                       + railway-companion/data/Railway_Cleaned.csv
                                       + build/Railway_Cleaned_iso.csv
    0.04s  audit                      OK
```

Artifacts:

| file | what it is |
|------|------------|
| `build/Railway_UK.duckdb` | the harness database: `railway_raw` (18 columns as landed) and `railway` (20 cleaned columns) |
| `Clean_Data/Railway_Cleaned.csv` | the clean CSV, written by the pipeline, byte-identical to the committed file |
| `railway-companion/data/Railway_Cleaned.csv` | the same bytes again, so the notebooks read the pipeline's output |
| `build/Railway_Cleaned_iso.csv` | same data, ISO dates, 24-hour times, LF |
| `build/audit.json` | the checks below plus both CSV hashes, machine-readable |

## Checks (13, all passing)

| check | result |
|-------|--------|
| row count preserved, raw to clean | 31,653 -> 31,653 |
| clean rows equal the snapshot | 31,653 |
| duplicate Transaction_ID | 0 |
| Edinburgh Waverley merged | 0 left, 383 rows say 'Edinburgh' (51 departures + 332 arrivals) |
| delay reasons are the clean set | No Delay, Signal Failure, Staffing, Technical Issue, Traffic, Weather |
| 'No Delay' filled for on-time rows | 27,481 |
| missing actual arrival belongs to cancelled journeys | 1,880 null, all 1,880 Cancelled |
| derived date columns duplicate their source | 0 rows differ, 0 null |
| price range | min 1, max 267, avg 23.44 |
| `Clean_Data/Railway_Cleaned.csv` vs the committed one | 6,672,521 bytes, identical to `git HEAD` |
| `railway-companion/data/Railway_Cleaned.csv` vs the committed one | 6,672,521 bytes, identical to `git HEAD` |
| CSV sha256 vs the hash pinned in the config | `361ba151713b4ef7110b91c294f824e6a34b90a17d4a6afda16e329c6ae2d7a4` |
| the two CSV copies against each other | identical, 6,672,521 bytes each |

`git status` after the run shows both committed CSVs unmodified: the pipeline
reproduces them exactly, in both places.

## Fresh checkout

The run was repeated in a directory cloned from this branch with an empty
`build/`, to prove nothing depends on files left behind by an earlier run: same
thirteen passes, 4.3s, `git status` clean.

## Re-run behaviour

`./run.sh` without `--fresh` reuses the database and recreates both tables, so a
second run gives the same result. The original `create database Railway_UK` failed
on the second run; the pipeline's create-or-open step cannot.

## Safety

- The target database is `Railway_UK_Rebuild_Test`. The engine refuses to create,
  drop or write into `Railway_UK` unless `--allow-production` is passed, and the
  refusal is one sentence. Covered by `tests/test_guardrails.py`.
- `--fresh` on SQL Server drops the target database (single-user, then DROP). It is
  the only destructive step, it only runs when asked, and the guard applies to it
  too.
- No credential is committed: the config ships empty user and password fields, and
  `RAILWAY_DB_USER` / `RAILWAY_DB_PASSWORD` override them.

## Proof on a real runner

`.github/workflows/rebuild.yml` is the acceptance proof: SQL Server 2022 in a
service container on `ubuntu-latest`, ODBC Driver 18, the pipeline's own SQL
files, then `scripts/verify_acceptance.py` and a `git diff --exit-code` on the
committed CSVs. It needs no secrets and no paid service.

**Status: not yet run.** There is no way to trigger it from here: the copy of the
repository has no remote that can be pushed to (its only remote is the local
clone of the upstream), and no credential for any GitHub repository exists in
this environment. The workflow's shape is pinned by `tests/test_ci_workflow.py`,
which also checks that every shell block is valid bash, and the acceptance gate
was run locally against the DuckDB harness: 7 checks, 31,653 rows, both hashes
matching. What is missing is the runner itself, not the assertions.

## Not exercised here

- **The SQL Server path.** This environment has no SQL Server, no `unixODBC` and no
  root to install one, so `pyodbc` cannot even be imported. With the shipped
  default, the preflight stops the run with one sentence and points at
  `--engine duckdb`. `tests/test_sqlserver_engine.py` drives the same code through
  a stand-in `pyodbc` and checks the connection string, the idempotent
  create-database, the pass-through of the shipped SQL, the bulk insert shape and
  the `--fresh` drop. That proves the wiring, not that SQL Server accepts the
  statements. The first run on a Windows machine with `ODBC Driver 17` is the real
  test.
- The offline wheel install (`install_offline.bat`): the wheels were downloaded
  here and checked to be the right platform and Python tags, but `pip install
  --no-index` was not run on Windows.
- The PBIX, the notebooks, the site and the enrichment scripts' API calls: out of
  scope for phase 1. The scripts themselves were repointed at the config.

## The report file (22 Dec)

The .pbix stores its report in the new report format (Report/definition/...), not
the old Layout part a .pbit needs, so the report side is delivered as a Power BI
Project: `scripts/build_pbip.py` rebuilds the model from the .pbix's own metadata
tables and copies the 171 report files byte for byte. Ten queries repointed at
https://raw.githubusercontent.com/AdhamrEDA11/rail-intelligence-data/main/.
The original .pbix is never modified.

## The .pbip schema (22 Dec, after the first delivery failed to open)

The first project file carried
`.../fabric/item/pbip/definitionProperties/1.0.0/schema.json`, which does not
exist; Desktop refused the file with "Expected '$schema' property ... to follow
patterns ^https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.[0-9]+/[0-9]+/schema.json$".
The correct URL is `.../fabric/pbip/pbipProperties/1.0.0/schema.json`.

`build_pbip.py` now validates every project file against the schema it names
before the folder is delivered, and fails the build if an authored file's schema
does not resolve or its body does not validate. 5 authored files validate, 13
copied files validate, and 151 copied files name a schema version Microsoft has
not published (visual container 2.15.0 is a 404 today) - those are Desktop's own
bytes, copied verbatim, and are reported rather than rewritten.

## The M bug (22 Dec, after the second open failed)

`{"station_name", text}` is not valid M: a primitive type literal must be written
`type text`, otherwise the name is parsed as an identifier and Power BI answers
"The name 'text' wasn't recognized". Six of the ten queries failed on it. The
generator now emits `type <name>` for every primitive and `Int64.Type` unchanged,
and uses QuoteStyle.Csv on all ten (None would split fields containing commas).

The delivery gate now lints every partition expression as M: bare primitive names
in a TransformColumnTypes list, unknown type literals, any Encoding other than
65001 (the published files are UTF-8), any QuoteStyle other than Csv, a leftover
File.Contents or Sql.Database, and unbalanced brackets. A lint problem fails the
build.

Why the earlier verification missed it: it applied the transformations in Python,
which checks the data, not the M. That gap is what the lint closes. The remaining
honest limit: no M engine runs these expressions before delivery.
