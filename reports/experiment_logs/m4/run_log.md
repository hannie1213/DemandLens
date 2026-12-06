# M4 EDA, window and feature execution log

Execution date: 6 December 2026. Input: `data/processed/daily_category.csv` (10 selected categories, 61 days). Analysis uses the development period 1–31 October 2019 (310 category-days) only; window and feature files cover the full calendar 1 October – 30 November 2019.

## Inputs and preparation

| Item | Value |
|---|---|
| Daily table | data/processed/daily_category.csv |
| Rows | 610 (10 categories x 61 days) |
| Date range | 2019-10-01 .. 2019-11-30 |
| Development period | 2019-10-01 .. 2019-10-31 (310 category-days) |
| Prediction target | total purchase events in the 7-day target week |
| Lookbacks | 7 / 14 / 28 days |

## Experiment 1: exploratory data analysis (EDA)

Purpose: characterise the target and inputs on development-period data only, and surface anything that must inform feature design.

Operation: five analyses over the 310 development category-days, rendered by `scripts/run_eda.py` into `reports/figures/eda_*.png`.

Result:

| Analysis | Result |
|---|---|
| Purchase concentration | top-1 category (smartphone) 72.4%; top-3 88.4% |
| Zero-purchase days | only Keds: 5 of 31 days (16.1%) |
| Day-of-week | Friday highest / Tuesday lowest, about 1.1x (weak) |
| Trend | mid-month peak then decline; first/last week similar |
| Funnel | View->Cart 4.2%, Cart->Purchase 67.1%, View->Purchase 2.8% |

Conclusion: the target is highly concentrated, and zero-purchase days are rare and category-specific (Keds only). Weekday and trend effects are weak over a single month, so calendar and short rolling features are included but are expected to be weak predictors. Funnel figures are event-count ratios, not unique-visitor conversion rates.

## Experiment 2: zero-purchase real-zero vs gap verification

Purpose: decide whether the five Keds zero-purchase days are genuine zeros or collection gaps, because upstream aggregation fills missing dates with zeros.

Operation: three signals on development-period data: (1) dense-table check (rows per category), (2) Keds browsing volume on the five zero days, (3) Poisson zero probability at the Keds daily-purchase mean.

Result: every category has 31/31 rows (no missing dates); Keds views stay positive on all five days (324-482); Poisson P(0) = 18.7%, close to the observed 16.1% (5/31).

Conclusion: the zero values are genuine zero purchases, not gaps. The zero-purchase feature therefore reflects real low demand rather than missing data.

## Experiment 3: sliding-window construction

Purpose: build leak-free sliding windows with configurable lookback, and record input and target date spans in metadata.

Operation: `scripts/build_windows.py` runs `make_windows` for lookback 7/14/28, horizon 7, step 1, per category. Each target starts on input_end + 1 day.

Result: 480 / 410 / 270 windows (48 / 41 / 27 per category). Temporal split: train 170 / 100 / 0, validation 10, test 20.

Conclusion: L=28 has zero training samples under the split rules (train origin at most 2019-10-23, earliest 28-day origin 2019-10-28). This is a data-quantity limit of the two-month primary history, not a code defect.

## Experiment 4: feature engineering

Purpose: implement the 28 features of the feature table with two ablation switches for downstream experiments.

Operation: `scripts/build_features.py` runs `build_features` with both switches on and writes `windows_lookback{7,14,28}.csv`.

Result: 28 features = 5 purchase + 9 views/cart + 4 calendar + 10 one-hot. Switch combinations 28 / 19 / 18 / 9. Neutral fallbacks: trend -> 0.0, week-over-week ratio -> 1.0, conversion ratio -> 0.0. Calendar uses Malaysia federal holidays (2019-10-27 Deepavali, 2019-11-09 Maulidur Rasul; December-February dates added for the five-month datasets).

Conclusion: L=7 has 7 constant columns (three *_prev7_total = 0, three *_trend = 0.0, purchase_wow_ratio = 1.0) because the previous week lies outside a 7-day input window, so trend signal requires L>=14. `purchase_last14_total = purchase_last7_total + purchase_prev7_total` and `purchase_last7_avg = purchase_last7_total / 7` are mathematically redundant but retained per the feature table.

## Experiment 5: leakage audit

Purpose: prove that no feature reads target-period or future information.

Operation: 13 automated tests (8 window + 5 feature), including a counterfactual test that replaces all purchases after the prediction origin with 999.

Result: 13 passed in 0.068s. In the counterfactual, all features stay unchanged while the target (y) changes.

Conclusion: features use input-window data only; target-week calendar features (weekday, month, holiday) are deterministic and public at prediction time, so they carry no leakage.

## Executed checks

- python scripts/run_eda.py: success, 5 figures written to reports/figures/.
- python scripts/build_windows.py: success, windows_lookback{7,14,28}.csv written (480/410/270 rows).
- python scripts/build_features.py: success, 28-feature tables written.
- PYTHONPATH=src python tests/test_windows_leakage.py -v: 13 passed.

## Remaining items

Report chapters (EDA and Feature Engineering) and the personal-contribution appendix are written separately from this log. Ablation experiments are run and analysed by M6. Model training and evaluation scores are M5's and were not run here.

## Note of 6 December 2026: month feature removed

`cal_target_month` has since been removed from `build_features.py` (see the change log in `docs/evaluation_protocol.md`): with five months of data each month occurs once, so the linear models used it as a time index. `python scripts/build_features.py` was run again. `data/processed/windows_lookback{7,14,28}.csv` now carry 27 features (5 purchase + 9 views/cart + 3 calendar + 10 one-hot; switch combinations 27 / 18 / 17 / 8), the same rows, and every other column unchanged. The calendar features are now weekday, cross-month and holiday; the counts in Experiment 4 and the executed checks above describe the run before the removal.
