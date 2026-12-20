# Baselines, and the 14.2% figure

The 14.2% figure is not reproduced by this pipeline, and nothing here is tuned to
make it appear. This note records what the figure is, where it comes from, and
what the committed code actually produces, so the two are never confused.

## 14.2% - the legacy figure

14.2% appears as the forecast baseline on the PBIX *Machine Learning* page and in
five documents: the English project documentation (pages 32 and 38), the Phase 2
system analysis (pages 23 and 34), the Arabic documentation (pages 35 and 41),
and the presentation (page 14 of 19, as "Baselines 14.2% - 29.0%").

It is not produced by any committed code. `01_forecasting.ipynb` defines two
baselines, Seasonal Naive and Moving Average, and neither reports 14.2; the
notebook, `outputs/` and `README` contain no occurrence of the number at all.

**Status: legacy figure, method unrecorded.** It stays in the documents as the
number they carry. It is not a target, and no parameter in this repository is set
to reproduce it. Twelve plausible definitions of the metric were tried against
the same data and the same split, and none of them lands on 14.2%, so the figure
cannot be reconstructed from the data without knowing the method behind it. That
question stays open; it is not answered by choosing a definition that fits.

## What the committed code produces

From `railway-companion/outputs/model_comparison.csv`, as shipped. Each figure is
the mean MAPE across the notebook's seven targets (rides, tickets, revenue, and
the standard and first-class split of each), trained on January-March 2024 and
tested on April 2024:

| method | family | mean MAPE | range across the seven targets |
|--------|--------|-----------|--------------------------------|
| Gradient Boosting | model | 11.00% | 5.92 - 22.39 |
| Linear Regression | model | 14.56% | 9.00 - 24.73 |
| Random Forest | model | 19.51% | 12.45 - 28.47 |
| Moving Average | baseline | 22.23% | 13.44 - 34.19 |
| Seasonal Naive | baseline | 28.95% | 17.74 - 55.80 |

An independent recomputation from `Railway_Cleaned.csv` with the notebook's own
split reproduced all five figures to two decimal places.

Read straight: the two baselines in the notebook are 22.23% and 28.95%, so the
best model beats the better baseline by about half (11.00 against 22.23), not by
the 23% the 14.2% figure implies. If one headline baseline number is needed,
22.23% is the one the code supports, and it is labelled Moving Average.

## Rule for anything added later

Any baseline added to this project is labelled by the method that produced it and
reported with the number that method produces, in this file and wherever it is
quoted. No figure is adjusted to match a document, and no document is adjusted to
match a figure without saying so.
