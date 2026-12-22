# What the report runs on

Eleven tables, 44 measures, six relationships. The model was rebuilt from the
team's `.pbix` metadata, not retyped:

| table | rows | where it comes from |
|---|---|---|
| `fact_journey` | 31,653 | `fact_journey.csv`, one row per ticket journey |
| `dim_station` | 31 | `dim_station.csv` |
| `dim_date` | 145 | `dim_date.csv`, 2023-12-08 to 2024-04-30 |
| `fact_weather_daily` | 3,751 | `fact_weather_daily.csv` |
| `station_nearby_places` | 703 | `station_nearby_places.csv` |
| `ml_may_summary` | 3 | `ml_may_summary.csv` |
| `ml_class_demand` | 2 | `ml_class_demand.csv` |
| `ml_model_comparison` | 35 | `ml_model_comparison.csv` |
| `ml_monthly_totals` | 5 | `ml_monthly_totals.csv` |
| `ml_daily_actual_and_forecast` | 152 | `ml_daily_actual_and_forecast.csv` |
| `_Measures_` | - | the 44 measures |

Each query reads its CSV over HTTPS with explicit type steps, because a CSV
arrives as text and the DAX depends on real dates, times, numbers and booleans.
The refresh is the only manual step: the pipeline republishes the CSVs every day,
and the report picks them up when it refreshes.
