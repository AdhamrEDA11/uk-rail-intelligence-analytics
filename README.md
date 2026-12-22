[![The cover of the Analysis & Design document](images/00-analysis-and-design.png)](docs/analysis-and-design.pdf)

**[Read the Analysis & Design document (PDF)](docs/analysis-and-design.pdf)** · 32 pages, with the use cases, the data model, the diagrams, the testing and the deployment

# UK rail intelligence: four months of ticket journeys, modelled and reported

31,653 ticket journeys sold between 1 January and 30 April 2024, cleaned in SQL Server, modelled
into a five-table star schema, forecast for May 2024 and reported in an eight-page Power BI report.
Everything behind the report runs on a schedule in GitHub Actions: the report reads its tables over
HTTPS, and its only manual step is a refresh. Beside the pipeline the repository holds the project's
own documents, its presentation and the companion web app.

| | |
| --- | --- |
| **Question** | Where does the network earn, where does it lose time, and how many tickets will May 2024 sell? |
| **Data** | 31,653 ticket journeys over 121 days, with route, ticket class and type, purchase channel, price, journey status and delay reason; 31 stations; 3,751 station-day weather rows; 703 places near stations |
| **Model** | Five tables in SQL Server (`fact_journey`, `dim_station`, `dim_date`, `fact_weather_daily`, `station_nearby_places`) plus the five ML tables the forecast page reads |
| **Report** | Eight pages in Power BI: Home, Executive Overview, Revenue & Tickets, Network Map, Time & Delays, Weather Impact, Station Explorer, Machine Learning |
| **Answer** | £741,921 of revenue on 31,653 journeys at £23.44 a journey; 13.18% delayed or cancelled, and 42.2 minutes of average delay when a journey runs late; May 2024 forecast at 8,094 tickets and £189,957 |

![The Executive Overview page of the eight-page Power BI report](screenshots/02-executive-overview.png)

*The Executive Overview page of the eight-page Power BI report.*

**Dashboard PDF:** [`dashboard/Rail-Intelligence-Dashboard.pdf`](dashboard/Rail-Intelligence-Dashboard.pdf) · The 8-page Power BI report, rendered from the report's own pages on 22 December 2026. It is a page-by-page capture of the live report, not a native Power BI PDF export.

**The question.** A ticket dataset holds the money and the time at once: what was sold, on which
route, in which class, through which channel, and what happened on the day. Read one row at a time it
answers nothing. Read as a model, it answers the three questions a network operator actually asks:
which routes carry the revenue, where the delay comes from, and what next month will sell.

**What it found.**
- £741,921 of revenue on 31,653 journeys, £23.44 a journey. January is the strongest month at
  £199,618 and February the weakest at £159,374; May 2024 is forecast at £189,957.
- 4,172 journeys, 13.18%, were delayed or cancelled. A delayed journey runs 42.2 minutes late on
  average, measured as the mean of `delay_minutes` over the 2,292 journeys marked Delayed, the 18 of
  them recorded at 0 minutes included; leaving those 18 out gives 42.5, which is the figure the
  project's earlier documents carry. Weather is the largest single reason (1,372 journeys), ahead of
  signal failure (970), staffing (809) and technical issues (707).
- Standard class carries 90.3% of journeys and First Class 9.7%. Advance tickets are the largest
  type (17,561), then Off-Peak (8,752) and Anytime (5,340).
- Of five forecast models, Gradient Boosting is the most accurate at 11.0% mean error across the
  seven targets, against 14.56% for linear regression and 22.23% for the better of the two
  baselines.

**Running it.** The pipeline is seven numbered notebooks in `notebooks/`, run in order by
`.github/workflows/daily.yml` every day at 01:00 UTC, or on demand from the Actions tab. On a
machine with no SQL Server, `--engine duckdb` runs the same SQL files against a local file:

```bash
python -m pip install -r requirements.txt
python -m jupyter nbconvert --to notebook --execute --inplace notebooks/01_pull.ipynb
# 02 through 07, in order
```

## At a glance

| Journeys | Revenue | Average fare | Delayed or cancelled | Average delay | May 2024 forecast |
| --- | --- | --- | --- | --- | --- |
| 31,653 | £741,921 | £23.44 | 13.18% | 42.2 min | 8,094 tickets · £189,957 |

Every figure on this page is produced by the pipeline and republished daily. The ten tables it writes
live in [rail-intelligence-data](https://github.com/AdhamrEDA11/rail-intelligence-data), beside a
`manifest.json` that records the run which produced them.

## The question

The data arrives as one flat export of ticket sales: purchase date and time, journey date and time,
route, ticket class and type, channel, railcard, price, status, delay minutes and delay reason. Each
row is a journey someone bought. Nothing in it is modelled, several columns are free text, and two
date columns were added later as copies of the originals.

The job was to clean that once, in a way a rerun reproduces exactly, model it so every table joins on
a real key, answer the three questions above, and make the answer survive the next data refresh
without anyone opening a file.

## The data

One CSV, `railway.csv`, 31,653 rows and 18 columns, covering 1 January to 30 April 2024 (121 journey
days). Alongside it, three enrichment files: 31 stations with coordinates, daily weather for those
stations, and 703 places within walking distance of them.

| Column group | What it holds |
| --- | --- |
| Ticket | `Transaction_ID`, `Price`, `Ticket_Class`, `Ticket_Type`, `Railcard`, `Refund_Requested` |
| Purchase | `Date_of_Purchase`, `Time_of_Purchase`, `Purchase_Type`, `Payment_Method` |
| Journey | `Date_of_Journey`, `Departure_Station`, `Arrival_Station`, `Departure_Time`, `Arrival_Time` |
| Outcome | `Journey_Status`, `Reason_for_Delay`, `Actual_Arrival_Time`, `Delay_Minutes` |

Two columns, `Journey_Date_Clean` and `Purchase_Date_Clean`, were added to the cleaned file and are
exact copies of their sources on all 31,653 rows. The report reads them, so the pipeline keeps them
and asserts they stay equal to the originals.

## From one CSV to a star schema

| Table | Rows | Grain |
| --- | --- | --- |
| `fact_journey` | 31,653 | one row per ticket journey, with the measures the report sums |
| `dim_station` | 31 | one row per station, with coordinates |
| `dim_date` | 145 | one row per day, 8 December 2023 to 30 April 2024 |
| `fact_weather_daily` | 3,751 | one row per station per day: temperature, rain, wind |
| `station_nearby_places` | 703 | one row per place near a station, with category, rating and hours |

Six relationships join the facts to the dimensions on real keys, and the five ML tables the forecast
page reads are built from the forecast notebook's outputs rather than by hand. The cleaning is six
normalisation rules from the project's own script, unchanged: station names, delay reasons, the
`No Delay` fill, price bounds, and the two derived date columns.

## The pipeline

Seven notebooks, each one a step, with the shared code in `pipeline/`:

```
01 pull         fetch the pinned inputs from one upstream commit, verify each sha256
02 clean load   raw CSV -> railway_raw -> railway -> six cleaning rules -> clean CSV + audit
03 model        staging tables -> star schema -> nine assertions
04 forecast     train Jan-Mar, test April, forecast May 2024 with a 90% range
05 recommender  the companion web app's data: best time to book, route estimates, similar places
06 publish      five ML tables -> ten CSVs -> manifest -> push to the data repository
07 verify       acceptance gate, published-file hashes, the report's data path
```

Nothing is configured in code: paths, database, pinned hashes and expected counts live in
`config/pipeline.toml` and `config/sources.toml`. Credentials never enter the repository. The only
secret the workflow holds is the deploy key that publishes the data repository.

The report reads the published tables from
`https://raw.githubusercontent.com/AdhamrEDA11/rail-intelligence-data/main/<table>.csv`, so a
refresh picks up whatever the last run published, wherever the report is opened.

## The report

Eight pages, in the order they are read:

| Page | What it shows |
| --- | --- |
| Home | the landing page and navigation |
| Executive Overview | the five headline cards, monthly tickets, the busiest routes, class share |
| Revenue & Tickets | revenue by month, route, class, type and channel |
| Network Map | departures by station on a map, with each station's share |
| Time & Delays | delay rate, average delay, reasons, by hour and by day of week |
| Weather Impact | temperature, rain and wind against the share of journeys affected |
| Station Explorer | places near each station, with category, rating and opening hours |
| Machine Learning | the May forecast, its range, and the five models compared |

The PDF in `dashboard/` is the report as exported; `dashboard/model.bim` is the semantic model it
runs on, rebuilt from the project's own `.pbix` metadata and kept beside the PDF so the measures can
be read without Power BI.

## What the run asserts

Any failure stops the job and the day is not published.

- `railway_raw` and `railway` both hold 31,653 rows, and no `Transaction_ID` repeats
- the exported CSV hashes to the pinned snapshot value (`sha256 361ba151...6ae2d7a4`, 6,672,521
  bytes)
- `dim_station` 31, `fact_weather_daily` 3,751, `fact_journey` 31,653, `dim_date` 145 days,
  `station_nearby_places` 703
- revenue 741,921.00; delayed plus cancelled 4,172 (13.18%); refunds 1,118; no journey without a
  station
- 121 actual days and 31 forecast days; the monthly tickets sum to 31,653
- every published file, fetched back over HTTPS, hashes to what the run recorded
- every input matches the sha256 in `config/sources.toml`
- the report's ten queries applied to the published files: no conversion failure, no null
  introduced; every DAX reference and visual binding resolved; every relationship joined on a real
  key

## What is in this repository

```
README.md                     this file
LICENSE                       MIT
requirements.txt              what the runner installs
.github/workflows/daily.yml   the schedule: the seven notebooks, in order
notebooks/                    the pipeline steps, numbered, with their outputs
pipeline/                     the shared code the notebooks import
sql/                          the project's own SQL, run as written
config/                       pipeline.toml (paths, database, pins), sources.toml (inputs)
dashboard/                    the report as PDF, and the model source beside it
docs/                         the Analysis & Design PDF, the contradictions, the baselines, the rebuild log
images/                       the cover of the Analysis & Design document
screenshots/                  the eight report pages, as exported
railway-companion/            the two analysis notebooks, kept as written
  website/                    the companion web app: index.html, app.js, style.css, uk.js
Documentation/                the project documents: the full documentation in English and Arabic,
                              the infographic as a vector SVG (and a PNG), the Phase 1 deliverables
Presentation/                 the project presentation, as PDF and as HTML
Python_Scripts/               the three scripts that built the enrichment files
report/                       the Power BI Project, rebuilt from the .pbix metadata
tests/                        the transform rules, the engine, the guardrails, the workflow
```

`data/` is not committed: every run rebuilds it, writing the clean CSV and the enrichment files to
`data/exports/`, the forecast outputs to `data/exports/forecast/`, and the ten published tables to
`data/published/` before they are pushed to the data repository.

`Documentation/` and `Presentation/` are the project's documents, rebuilt on 22 December so that
they describe what the pipeline does: the full project documentation in English (40 pages) and in
Arabic (39), the Phase 1 deliverables (15 pages), the Analysis & Design document (32 pages), the
infographic as a vector SVG with a PNG copy, and the presentation (18 slides) as both a PDF and a
self-contained HTML deck. They are the written record of the work the pipeline reproduces.

`Python_Scripts/` holds the three scripts that fetched the station, weather and nearby-place files.
They are kept for provenance and still carry the absolute paths of the machine they ran on; the
pipeline pins their output by sha256 instead of re-running them.

`railway-companion/website/` is the companion web app. It reads `data.js` from the same folder, which
notebook 05 writes on every run, so the app and the notebook cannot drift apart.

## What is not here

- The `.pbix` file itself. The report belongs to the machine it is opened on; what is here is the
  PDF, the model source and the project folder.
- The report has not been opened in Power BI Desktop in this repository's checks. Its data path,
  references, structure and schemas are verified; its rendering is not.
- A 14.2% baseline that survives in the Power BI file's Machine Learning page has no code behind
  it. The pipeline publishes the five models the notebooks produce, and the rebuilt documents print
  those five; `docs/baselines.md` records what the figure is and why it is not reproduced.
- The enrichment files are pinned inputs, not re-scraped: they cover a closed historical window and
  the scrapers need live sites.

The project began as a team project on the DEPI (Digital Egypt Pioneers Initiative) data analyst
program. This repository is the same analysis, rebuilt so it runs on its own.
