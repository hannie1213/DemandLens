# Evaluation audit execution log

Execution date: 4 December 2026. Scope: the evaluation grid and the artefacts the reported numbers depend on, after the protocol figures had been produced. Read-only audit: no file outside the evaluation layer was edited, and no arm, metric or reported value was changed. Every number below comes from `audit_checks.py` in this folder, run with the project virtual environment; the counterfactual rows each retrain the base arm and rescore the validation grid.

## What was checked

| Item | How it was checked | Result |
|---|---|---|
| Where the event labels come from | read `features/events.py` | `detect_site_events` references each day to a 15-day median centred on that day, so the label of day *d* uses d−7 … d+7 |
| Whether the labels reach the model | read `models/train.py`, `EVENT_SETS` | the base arm uses `events="input"`, i.e. `ev_input_promo_days_last7` and `_prev7`, so labels computed from up to origin+7 enter the input features |
| Size of that effect | three runs, same arm, different label definitions | MAE 122.41 → 412.41 → 1,230.99, see table below |
| Design matrix of the fitted arm | constants, identities, SVD of the standardised matrix | 9 of 20 columns constant, two exact dependencies, rank 9 of 11, condition number 1.9 × 10^16 |
| Number of rows fitted | `res["n_train"]` | 11,960 = 299 fitted categories × 40 training windows, not 2,989 |
| Which model the product page serves | read `models/model_card.json` | `target_end` 2020-02-29, 37,076 windows, i.e. refitted on all five months including the validation and test weeks |
| Whether the target-week label is ever used | searched the prediction files and their configuration names | `EVENT_SETS["all"]` contains `ev_target_promo_days`, a count taken inside the target window; one published entry carries it, `lgbm_raw_L14_all` (E1, lookback 14, target raw), so its row is not comparable to the other families |

## Event-label sensitivity, validation grid

| Promo labels | MAE | Median error | Max error | Promo days |
|---|---:|---:|---:|---:|
| Centred 15-day window (shipped) | 122.4054 | 11.692 | 39,791.9 | 16 |
| Trailing 15 days only | 412.4058 | 30.588 | 183,723.2 | 31 |
| No promo labels, outage imputation kept | 1,230.9859 | 75.353 | 587,124.8 | 0 |

Cells: 2,989. Fit rows: 11,960. Outage days: 3 in all three runs, so the table isolates the promo labels by holding imputation fixed — switching `events` off would also switch imputation off, which is why that switch cannot be used as an ablation of the labels.

The third row coincides with the number produced by `events="none"`, i.e. outage imputation contributes nothing to validation MAE. The gap between the first two rows is multiplicatively amplified because the target is a log-ratio: one unit of residual in log space multiplies the forecast by *e*.

## Design matrix

Constant on the fit rows (9 of 20): `purchase_prev7_total`, `purchase_trend`, `views_prev7_total`, `views_trend`, `cart_prev7_total`, `cart_trend`, `purchase_wow_ratio` at value 0 or 1, plus `cal_target_holiday` and `ev_input_promo_days_prev7` at 0. Seven of these belong to the behavioural feature block; the last two come from the calendar and event blocks.

Exact dependencies, maximum absolute deviation 0.0 on the fit rows: `purchase_last14_total ≡ purchase_last7_total + purchase_prev7_total`, `purchase_last7_avg ≡ purchase_last7_total / 7`. Both hold at every lookback, because the 14-day window is the 7-day window concatenated with the previous one.

After dropping the nine constant columns, 11 columns remain, two singular values are exactly zero, rank 9 of 11, condition number 1.9 × 10^16. The linear arm is an unpenalised least-squares fit, so coefficients are not identified; predictions are reproducible, coefficients and the permutation-importance split between collinear columns are not separable. No reported metric is affected, since all of them are functions of predictions.

## Changes made inside the evaluation layer

| File | Change | Why |
|---|---|---|
| `src/demandlens/evaluation/ablation.py` | E1 rows carry `config_name` and `improve_vs_B`; B is matched to the row's own lookback, and at lookback 7 falls back to baseline A, which is the same reference by construction | the protocol says entries are never pooled across configurations and that B is the one-week reference; without the column the reader cannot tell which config produced a row |
| same | `prediction_interval(..., split="test")` builds its band from validation residuals and reports point coverage only | a band built from test residuals would score the test split against itself |
| `tests/test_evaluation.py` | two tests: E1 config/lookback matching, and the test-split band source | the two behaviours above were unguarded |
| `notebooks/06_experiments_ablation.ipynb` | E1 display shows the new columns; E3 finding now reports the 11,960 fitted rows (131.57 → 77.30) and the seen-category gap (+22.2 → +303.1); E1 finding names the `events=all` entry | the earlier wording quoted 17,080 rows as in-sample, but 4,120 of those rows belong to held-out categories and are never fitted |
| `notebooks/07_error_analysis.ipynb` | the figure cell prints a repository-relative path | the stored output carried this machine's absolute path |

Test suite after the changes: 131 passed, 18 subtests passed. All validation numbers in E1–E5 and E7 are unchanged; only the columns of E1 grew.

## Disposition

| Finding | Action taken here |
|---|---|
| Centred event labels | recorded in the protocol audit note and in the limitations section of the report; no code edited |
| Constant and collinear columns | same; kept, since the feature list is fixed by the specification and the predictions do not depend on which solution the solver returns |
| Unpenalised fit on a rank-deficient design | recorded as a coefficient-interpretation caveat, not as a change to the scoring pipeline |
| Deployment model refitted on all five months | recorded; the deployed artefact is correct for serving, but its error is not the 104.96 quoted for the evaluated fit |
| Target-week event label in `EVENT_SETS["all"]` | found on one published entry, `lgbm_raw_L14_all`; recorded in the protocol audit note and identified by its config name in the E1 table; no code edited |
| E3 fitted on 2,989 rows (protocol wording) | corrected to 11,960 fit rows in the protocol audit note |
| "No entry produced a negative forecast" (protocol wording) | corrected: forecasts are clipped at zero by `predict_rows`, the minimum reported value is exactly 0.00, so the clip bound is active |

## Reproduction

```
.venv\Scripts\python.exe -u reports\experiment_logs\m6\audit_checks.py
```

Runtime is dominated by three full retrains of the base arm. The script prints the two tables above and the matrix diagnostics; it writes nothing to disk.

## Frozen test run, 5 December 2026

Command, run once from the repository root:

```
.venv\Scripts\python.exe -u scripts\run_experiments.py --split test
```

292.7 s. It wrote `reports/tables/test/` (E1–E5, E7 plus the four error tables) and `models/metrics.json`; the validation tables in `reports/tables/` were not touched. Pre-flight checks before the run: `fit_scope=train`, so the fit uses only windows whose target ends before 2019-11-30; the prediction files contain 1,708 test cells (4 origins × 427 categories) per configuration; every validation target ends 2020-01-25, strictly before the first test origin; `metrics.json` did not exist.

Headline, test grid, 1,708 cells:

| Entry | MAE | RMSE | WAPE | vs A |
|---|---:|---:|---:|---:|
| Baseline A | 322.9795 | 4,199.8151 | 0.4832 | — |
| **Final (shrink 0.1)** | **299.7860** | **3,963.4707** | **0.4485** | **+7.18%** |

83.1% of categories beat baseline A on test (76.6% on validation). Seen +7.18%, held out +7.19%. Ablations keep their validation order: E2 302.31 → 262.65, E3 262.65 → 309.79, E7 725.36 → 262.65, E4 L7 262.65 / L14 586.53 / L28 320.33.

Test MAE by origin is very uneven: 2020-02-01 28.57, 02-08 607.86, 02-15 319.97, 02-22 242.73. The 02-08 origin carries almost all of the error.

### Two disclosures

**1. The shrink weight does not transfer, and that is reported, not fixed.** On validation the weight 0.1 is the best of the checked values (106.73 → 104.96); unshrunk log-ratio scores 130.96. On test the order inverts: w=0.1 gives 299.79, w=0.75 gives 205.25, w=1.0 gives 231.72. The weight was selected on validation only, so it was left at 0.1 and the test grid was not used to re-select it; the sweep is recorded here as a diagnostic and must not be read as a proposal to change the configuration, which would turn the test split into a tuning set.

**2. A partial test run preceded the frozen one.** `reports/tables/test/e1_model_comparison.csv` carried a timestamp of 15:02:54, i.e. before this run at 15:10. Only E1 existed and `metrics.json` did not, so that attempt stopped before E2. Its thirteen E1 numbers are identical to the frozen run, digit for digit, which is what E1 must produce: it scores stored prediction files and fits nothing. No model was trained on test-period windows in that attempt, and no reported value depends on it. The artifact was overwritten by the frozen run.

### Interval coverage on test

`prediction_interval` leaves the coverage columns NaN on test: the band is built from validation
residuals, and leave-one-origin-out has nothing to hold out there. The frozen table therefore
reports the band and its width only. The share of test cells the validation band contains is
produced by `test_interval_coverage.py` in this folder, which reads the same prediction files,
rebuilds the band through `prediction_interval` on validation, and writes a new table:

```
.venv\Scripts\python.exe reports\experiment_logs\m6\test_interval_coverage.py
  -> reports/tables/test/prediction_interval_test_coverage.csv
```

| Level | Band (validation) | Test coverage | Per-origin range | Mean width |
|---|---:|---:|---:|---:|
| 50% | 10.98 | 0.3694 | 0.281 – 0.527 | 21.07 |
| 80% | 51.17 | 0.6856 | 0.567 – 0.874 | 87.86 |
| 90% | 116.70 | 0.8156 | 0.710 – 0.951 | 182.56 |
| 95% | 253.65 | 0.9087 | 0.822 – 0.984 | 358.47 |

Coverage falls short of nominal on test, and the per-origin range shows why: the 90% band covers
0.951 of the 2020-02-01 cells and 0.710 of the 02-08 cells, so the shortfall is one week rather
than a uniformly miscalibrated band. Nothing is fitted and no existing file is modified.

### Post-run addition to `metrics.json` (no rescoring)

The frozen run wrote `model_comparison` with baseline A and the final model only, which reads as
"7.18% better than the baseline" without showing that four normal entries score below it on the
same grid (linear 231.72, B_L28 243.36, rf 244.72, tree 269.89), that a fifth, `lgbm` at 240.74,
is the `events=all` row and not a model-family result, and that B_L14 at 299.42 is a tie. `append_e1_entries.py` in this folder copies the thirteen E1 numbers from the table the
frozen run wrote into a new top-level key `e1_all_entries`, sorted by test MAE, and records where
they came from in a `provenance` block. It is a top-level key rather than a fourth group under
`model_comparison` so that a reader iterating the three groups (all / seen / held_out) keeps
working unchanged. It fits nothing and predicts nothing: every pre-existing key is asserted
unchanged before the file is rewritten, and the test split is not scored a second time. The
evaluation code below the docstring line is untouched, so the run that produced these numbers is
still the run described above.

```
.venv\Scripts\python.exe reports\experiment_logs\m6\append_e1_entries.py
```

The `note` field in the same file ("run once after the evaluation protocol was frozen") is
written by the pipeline itself, not by this script; whether M1 has formally signed the freeze off
is still open, so the `provenance` block records what was run and when rather than asserting a
sign-off.

### Documentation fixes after the run

Two statements described behaviour the code does not have. Neither changes a number:

| Where | Was | Now |
|---|---|---|
| `ablation.py`, `prediction_interval` docstring | claimed the test split reports "the share of test cells the validation band covers" | says the coverage columns are NaN on test and points to `test_interval_coverage.py`, which produces that share as a file |
| `notebooks/06`, E4 markdown | "each arm is scored on its own available rows first" | "each arm reports how many origins it can serve (n_available); the scores are computed on the origins all three arms share" — the arms always share one sample, as the 2,989 equal counts show |
