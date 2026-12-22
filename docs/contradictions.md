# Contradictions in the project, found before the discussion

Every item below is a place where two files in the repository say different
things, or where a file says something the data does not support. Each one names
both sides and where they live. Nothing here has been silently reconciled: the
pipeline only fixes what is plainly wrong against the data, and the rest is a
decision for the team.

Found by reading: `README.md`, `SQL/SQLQuery1(railway_cleaning).sql`,
`SQL/SQLQuery2(Model).sql`, both notebooks, the three scripts in `Python_Scripts/`,
the PDFs in `Documentation/`, the presentation, and the model inside the Power BI
file kept on Drive, `Rail_Intelligence_Dashboard.pbix` (read directly, including
its ten Power Query expressions and its embedded table data).

---

## 1. The dashboard's five ML tables cannot be produced by the committed notebooks

**Side A.** The report's queries read
`C:\Users\asd\Downloads\ml_may_summary.csv`, `ml_class_demand.csv`,
`ml_model_comparison.csv`, `ml_monthly_totals.csv` and
`ml_daily_actual_and_forecast.csv` (its Power Query expressions, table by table).

**Side B.** `railway-companion/01_forecasting.ipynb` writes
`q1_may_2024_totals.csv`, `q3_ticket_class_demand.csv`, `model_comparison.csv`,
`q1_monthly_totals_with_may.csv` and `daily_actual_and_forecast.csv` into
`railway-companion/outputs/`. Different names, and in two cases different shapes:

- `ml_monthly_totals` has `type`, `month_label` and `month_no`. The notebook file
  has `date, rides, tickets, revenue`. Three columns exist in the report and
  nowhere in the output.
- `ml_daily_actual_and_forecast` has `tickets_low/high` and `revenue_low/high`.
  `daily_actual_and_forecast.csv` has no bounds at all; the bounds live in a
  different file, `q2_may_2024_daily_forecast.csv`.
- `ml_model_comparison` renames `model`→`Model` and `family`→`Type`.

**Verdict.** Side B is the reproducible one; side A was assembled by hand in a
Downloads folder. The pipeline now derives the five report tables from the
notebook outputs by code (`pipeline/ml.py`, mapping documented in the module),
so the report's shape is reproducible. Nothing in the repository recorded the
hand step, which is why the report could never be refreshed from a clean clone.

## 2. The dashboard shows six models; the code produces five

**Side A.** `ml_model_comparison` in the PBIX holds 42 rows: six models × seven
targets, including `Weekday average + month start`. The presentation said "Six
models compared on April" before the 22 December rebuild; the rebuilt deck says
"Five models compared on April".

**Side B.** `railway-companion/outputs/model_comparison.csv` holds 35 rows: five
models (Linear Regression, Random Forest, Gradient Boosting, Seasonal Naive,
Moving Average). No notebook cell builds a weekday-average baseline.

**Verdict.** Unresolved. The sixth model's numbers (MAE 11.39, MAPE 8.58 on rides,
and so on) exist only inside the PBIX. Either the cell that produced it was never
committed, or it was computed elsewhere. The pipeline publishes the five that the
code produces; the ML page will show five bars until the team either commits that
baseline or accepts five. Not fixed silently.

## 3. The 14.2% baseline: named in the Power BI file, absent from every rebuilt document

**Side A.** The PBIX's model comparison, on the Machine Learning page: "Average
error on April (%): Gradient Boosting 11.0; **Weekday average + month start
14.2**; Linear Regression 14.6; Random Forest 19.5; Moving Average 22.2; Seasonal
Naive 29.0". The dashboard export made from that page prints the same row.

**Side B.** `docs/baselines.md` (the phase-1 rebuild) records 14.2% as "the legacy
figure, method unrecorded", and a search of 12 candidate variants could not
reproduce it (closest 14.51 and 14.95). The rebuilt documents carry only the five
models the code produces: the full documentation on page 34, the Analysis & Design
document on page 20, the Arabic documentation on page 33, and the presentation on
slide 14 of 18, where the baselines read "22.2% - 29.0".

**Verdict.** Side A names the method, so it is a weekday average with a
month-start adjustment. But the code that produced it is still missing (item 2),
so the number cannot be recomputed exactly. The other five figures in that sentence do reproduce exactly
from `model_comparison.csv` (mean MAPE across the seven targets: 11.00, 14.57,
19.51, 22.23, 28.95), which is why this one stands out.

Tried on 22 Dec: a weekday average taken over Jan-Mar excluding the 1st and 2nd
of each month, with the 1st and 2nd forecast from their own training averages,
gives rides MAPE 8.67, MAE 11.47, RMSE 14.65 against the PBIX's 8.58, 11.39,
14.54. That is the right family of method and the wrong implementation: close
enough to confirm what it is, not close enough to publish as the same number. So
the pipeline publishes the five models the notebooks actually produce, and the
live report shows five bars; the PBIX keeps the sixth row until the team either
commits that baseline or accepts five.

## 4. The model script reads weather columns the CSV does not have

**Side A.** `SQL/SQLQuery2(Model).sql` inserts from `Temperature_Mean_C`,
`Precipitation_Sum_mm`, `Wind_Speed_Max_km_h`.

**Side B.** `Clean_Data/Weather.csv` has the headers `Temperature_Mean (°C)`,
`Precipitation_Sum (mm)`, `Wind_Speed_Max (km/h)`.

**Verdict.** Neither is wrong; the mapping happened in the SSMS Import Wizard and
was recorded nowhere. Anyone re-importing the CSV by hand gets different column
names and the model script fails. The rebuild writes the mapping down
(`pipeline/enrich.py`) and asserts the upstream headers, so a change upstream
stops the run instead of producing a silently empty column.

## 5. The cleaning script updates a table it never creates

**Side A.** `SQL/SQLQuery1(railway_cleaning).sql` runs `UPDATE dbo.railway ...`
six times.

**Side B.** No file in the repository creates `dbo.railway` or `dbo.railway_raw`,
and the script contains no `SELECT * INTO railway FROM railway_raw`. Both tables
arrived through the Import Wizard and a hand-typed `SELECT ... INTO` that was
saved in no file.

**Verdict.** The script cannot run on a clean server: it fails at the first
`UPDATE` with "Invalid object name 'dbo.railway'". The rebuild supplies the
missing two steps as SQL (`sql/01_raw_schema.sql`, `sql/02_working_copy.sql`).

## 6. The README's data model lists three tables; the model has five

**Side A.** `README.md`, "Data Model & Tools": "modeled via `SQLQuery2(Model).sql`
(`dim_station`, `fact_journey`, and `fact_weather_daily`)".

**Side B.** `SQLQuery2(Model).sql` also creates `dim_date` and
`station_nearby_places`, and both PDFs describe all five, with the ER diagram
showing eight relationships including `dim_date`.

**Verdict.** The README is wrong by omission. The two missing tables are used by
the dashboard (a date slicer, the station explorer).

## 7. The enrichment scripts only run on one machine

**Side A.** `README.md`: "Update local file paths and SQL Server connection
settings (`SERVER` / `DATABASE`) if running the scripts on another machine."

**Side B.** `Python_Scripts/fetch_stations_open_meteo.py` and
`fetch_weather_open_meteo.py` hard-code
`D:\Depi\Assignments\UK_Train_Rides(Final Project)\...` for both input and output,
and `scrap_nearby_places.py` writes `uk_stations_nearby_places_final.csv` into the
current directory, a filename the repository does not contain (the repo has
`uk_stations_nearby_places.csv`).

**Verdict.** The README is honest about the limit, which makes it a known gap
rather than a hidden one. Nothing here is fixed by the pipeline: it takes the
three enrichment CSVs as pinned inputs instead of re-running scrapers against
live APIs.

## 8. Two copies of the cleaned CSV, kept in step by hand

`Clean_Data/Railway_Cleaned.csv` and `railway-companion/data/Railway_Cleaned.csv`
are the same 6,672,521 bytes, and the notebooks read the second one. Nothing in
the repository regenerated either. A rebuild that refreshed one and not the other
would leave the dashboard and the notebook looking at different data. The
pipeline writes both from the same query and asserts they are identical.

## 9. The dataset is described as 18 fields; the file Power BI reads has 20

**Side A.** Both PDFs and the README describe the data as "31,653 rows x 18
columns".

**Side B.** `Clean_Data/Railway_Cleaned.csv` has 20 columns:
`Journey_Date_Clean` and `Purchase_Date_Clean` are added, are exact copies of
`Date_of_Journey` and `Date_of_Purchase` on all 31,653 rows, and no notebook,
script or SQL file reads them.

**Verdict.** Not an error, an undocumented decision. They are kept because the
report's queries point at the file, and the rebuild asserts they stay equal to
their source rather than dropping them.

---

## Checked and consistent

Not everything disagreed. These were recomputed from the data and match what the
documents claim: 31,653 journeys; £741,921 revenue; 13.18% delayed or cancelled
(documents say 13.2%); average delay on affected journeys 42.2 minutes; 1,118
refund requests; 31 stations; 3,751 weather rows (31 × 121 days); 703 nearby
places; May 2024 forecast 8,094 tickets and £189,957; tickets model error 5.9%
(Gradient Boosting, 5.92 in the comparison file); 44 measures in the report;
121 journey days (1 Jan - 30 Apr 2024).
