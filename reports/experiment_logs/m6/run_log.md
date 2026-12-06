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

## Re-run after removing the `all` event set, 6 December 2026

The tables above describe the configuration of 4-5 December (linear, log-ratio target, shrink 0.1, centred promotion labels). After the promotion labels were made causal on 4 December, M5's final model became linear, relative target, shrink 0.4, and the M6 tables no longer matched it. This run brings them back in line.

### What changed

| File | Change | Why |
|---|---|---|
| `scripts/experiments/product_home/run_models.py` | tuning runs `events` in (`none`, `input`) only | the `all` set counts promotion days inside the target week, which a forecaster does not know |
| `scripts/experiments/product_home/run_shrink.py` | drops `events == "all"` rows before picking one configuration per family | so no `all` configuration can be a final-model candidate |
| `src/demandlens/evaluation/ablation.py` | `EXPERIMENT_BASE` = linear, relative target, shrink 0.4; E7 compares raw with relative; permutation importance runs without shrinkage; tree rules keep the log-ratio target | the base arm is now the final configuration; the tree printer reads leaf values as log-ratios |
| `scripts/export_figures.py` | the final model's label reads `shrink w=0.4` | it showed the old weight |
| `reports/experiment_logs/m6/append_e1_entries.py` | the rank note and date are computed from the table | the old note named entries that no longer exist |
| `reports/experiment_logs/m6/stability_by_origin.py` | new | per-origin improvement of the final model and of the random-forest reference, written to `reports/tables/stability_by_origin.csv` |

### Model selection

Stage 1 never used the `all` set, so `cv_summary.csv` is unchanged. In `cv_all_configs.csv` and `e6_tuning_results.csv` the six `all` rows were removed; every other row comes from runs that do not depend on them. `run_shrink.py` was then run in full: it refits the nine per-family candidates on every validation origin and on the test, scores every shrink weight and saves the final model.

- Chosen on CV: linear, relative target, lookback 7, w = 0.4 (seen +20.5%, held out +6.6%), as before. `models/final_model.joblib` is byte-for-byte identical and `models/model_card.json` has the same content.
- LightGBM's candidate changes from `lgbm_raw_L14_all` to `lgbm_raw_L14_input` (CV-optimal w = 0.1 instead of 0.2). The other twelve prediction files are identical to the previous ones.
- `reports/predictions/lgbm_raw_L14_all.csv` was removed; `lgbm_raw_L14_input.csv` replaces it.

### Commands

```
python scripts/experiments/product_home/run_shrink.py
python scripts/run_experiments.py
python scripts/export_figures.py          (feature_importance.csv deleted first so it is recomputed)
python scripts/run_experiments.py --split test          (the old models/metrics.json removed first)
python reports/experiment_logs/m6/test_interval_coverage.py
python reports/experiment_logs/m6/append_e1_entries.py
python reports/experiment_logs/m6/stability_by_origin.py
python -m pytest tests -q                 139 passed
```

The test grid was scored again, once, because the protocol changed; the metrics of the superseded configuration were replaced. Notebooks 05, 06 and 07 were re-executed and their findings rewritten.

### Headline

| | Validation (2,989 cells) | Test (1,708 cells) |
|---|---:|---:|
| Baseline A MAE | 108.58 | 322.98 |
| Final MAE | 88.31 | 298.73 |
| Improvement, all / seen / held out | +18.67% / +20.53% / +6.60% | +7.51% / +6.72% / +17.97% |
| Categories beating A | 71.7% | 76.6% |

On test nine entries score below the final model (XGBoost 241.36, baseline B L28 243.36, random forest 244.43, SVR 250.33, CatBoost 255.03, LightGBM 267.10, tree 282.83, linear unshrunk 284.95, k-NN 292.85).

### Instability

| Week (origin) | Final vs A | rf log-ratio L28, w = 0.1, vs A |
|---|---:|---:|
| worst validation week (2019-12-07) | −54.7% | +3.1% |
| best validation week (2020-01-04) | +71.4% | +3.3% |
| test week from 2 February (2020-02-01) | −88.9% | +11.3% |
| two-month robustness check, seen / held out | −9.9% / −4.0% | not run (lookback 28 needs more history) |

The random forest at w = 0.1 gains +0.8% on validation and +3.5% on test, beats A on 92.6% / 89.1% of seen / held-out categories in the test weeks, and its worst week is −9.2%. It is reported as the steadier reference, not as a replacement: it was not the CV choice.

### Ablations under the new base

| Arm | Validation MAE | Test MAE |
|---|---:|---:|
| base (final configuration, fitted once) | 236.76 | 572.15 |
| purchase only (E2) | 235.32 | 587.55 |
| with category identity (E3) | 199.56 | 409.99 |
| lookback 14 / 28 (E4) | 119.85 / 197.40 | 310.70 / 480.43 |
| raw target (E7) | 536.49 | 742.08 |

The base arm is fitted once on targets before 30 November and loses to baseline A, while the same configuration refit at every origin (E1) beats it. The previous base (linear, log-ratio, no shrinkage) scored 122.41 only with the centred labels; with causal labels the same arm scores 718.93 on validation. Ablation deltas are therefore compared within the single-fit harness only.

## Ablations refit like the model selection, 6 December 2026

The single-fit harness above described a model that was never selected, so the ablation arms now use the fitting scheme of the model selection.

### What changed

| File | Change | Why |
|---|---|---|
| `src/demandlens/models/train.py` | `fit_scheme` (`once` default, `rolling`); `rolling_fit_indices`, `rolling_predictions`; `load_product_home` records every window whose target touches an outage day (`target_outage`) | `rolling` reproduces `run_models.run_cv` / `run_test`: a fit before each validation origin on targets ending before it, one fit before 1 February for the test weeks; the fit pool includes windows off the weekly grid, so outage windows must be known for all of them |
| `src/demandlens/evaluation/ablation.py` | `_experiment_run` passes `fit_scheme="rolling"` (`ARM_FIT_SCHEME`) | E2, E3, E4 and E7 now describe the final model; `tree_rules` and `permutation_importance` keep the single fit |
| `src/demandlens/models/registry.py` | `ShrinkToLastWeekRegressor` clips the inner forecast at zero before shrinking | the order `run_shrink.py` used when the weight was chosen; it was the only difference between the engine and the saved predictions |
| `tests/` | rolling-scheme, ablation-scheme and clip-order tests | 143 tests |

### Checks before the run

- The rolling engine reproduces `reports/predictions/final_linear_relative_L7_input_w0.4.csv` on all 4,697 rows (largest difference 0.005, the rounding of the file): validation 88.3075, test 298.7283. Before the clip-order change validation was 88.3291, because the inner model forecasts below zero on 83 windows of origin 2020-01-04.
- The single fit still scores 236.76 on validation, as above.
- The deployed model gives no negative inner forecast on any of the 59,353 windows of the five-month table, so the clip-order change leaves every forecast of `models/final_model.joblib` unchanged.
- The first validation origin has the same training windows under both schemes and gives identical forecasts (asserted in `tests/test_models.py`).

### Commands

```
python scripts/run_experiments.py --only E2,E3,E4,E7
python scripts/run_experiments.py --split test --overwrite     (the previous test tables and metrics.json kept aside first)
python reports/experiment_logs/m6/append_e1_entries.py
python -m pytest tests -q                                      143 passed
```

The test split was scored a second time because the ablation fit scheme changed. E1, E5, `error_by_weekday.csv`, `error_by_size.csv`, `origin_spread.csv` and `prediction_interval.csv` came out byte-for-byte identical, since they only score the saved prediction files; the model choice is not affected. The four ablation tables in `reports/tables/` and `reports/tables/test/` and the `ablation` block of `models/metrics.json` are new.

### Ablations, rolling refit

| Arm | Validation MAE | Test MAE |
|---|---:|---:|
| base (final configuration) | 88.31 | 298.73 |
| purchase only (E2) | 104.43 | 335.13 |
| with category identity (E3) | 113.99 | 228.65 |
| lookback 14 / 28 (E4) | 103.20 / 100.89 | 279.72 / 268.94 |
| raw target (E7) | 406.51 | 597.30 |

The relative target and the behavioural features help in both periods. Category identity and the longer lookbacks lose on the pooled validation MAE, on which the base arm was chosen, and win on test; on validation 54–55% of categories already do better with them. The reading is in `docs/evaluation_protocol.md` (second update of 6 December).

## Selection on the typical-category score, 6 December 2026

Superseded by the next section: the selection is back on the pooled MAE, and this configuration is kept as a sensitivity analysis.

The pooled MAE let smartphones (about half the error) choose the model. The selection now uses 1 − AvgRelMAE on seen categories, and the final model changed.

### What changed

| File | Change | Why |
|---|---|---|
| `src/demandlens/evaluation/metrics.py` | `avg_relative_mae` (geometric mean of per-category MAE ratios) and `bootstrap_improvement` (two-way bootstrap over categories and origins, paired differences); `per_category_table` takes a `key` | the selection score and its uncertainty; E5 needs a cell key |
| `config/product_home.yaml` | `modelling.selection_metric: avg_rel_imp_A_seen`, `modelling.report_separately: {smartphones: ...}` | the score is configuration, not code |
| `scripts/experiments/product_home/run_models.py` | `score` adds `avg_rel_imp_A_*`, `imp_A_*_ex_smartphones`, `imp_A_smartphones`; `best_first` orders every candidate by `SELECT` | per-family configurations, tuned families and the two-month check follow the score |
| `scripts/experiments/product_home/run_shrink.py` | shrink weight and final model chosen by `best_first`; `selection_bootstrap.csv`; stale prediction files removed; card records the rule | one rule from stage 1 to the final model |
| `src/demandlens/evaluation/ablation.py` | `EXPERIMENT_BASE` = linear, log-ratio, lookback 14, shrink 0.4; E7 arms raw / relative / log-ratio; `avg_rel_improve_vs_A` in E1 and the arm tables; E5 matched on (category, target week) | the base arm is the new final model; the sample id carries the lookback, so E5 failed for a lookback-14 model |
| `scripts/run_experiments.py`, `append_e1_entries.py` | `avg_rel_improve_vs_A` in `metrics.json` | |
| `reports/experiment_logs/m6/stability_by_origin.py` | the random-forest reference takes its CV-chosen weight from `shrink_cv.csv` | it was hard-coded to w = 0.1 |
| `scripts/export_figures.py` | the final model's label reads the weight from the model card | |
| `tests/` | AvgRelMAE, bootstrap and E5 cell-matching tests | 148 tests |

### Commands

```
python scripts/train_all.py                                     run_models.py (2,445 s) then run_shrink.py
python scripts/run_experiments.py
python scripts/export_figures.py                                (feature_importance.csv deleted first)
python reports/experiment_logs/m6/stability_by_origin.py
python scripts/run_experiments.py --split test --overwrite
python reports/experiment_logs/m6/append_e1_entries.py
python reports/experiment_logs/m6/test_interval_coverage.py
python scripts/experiments/product_home/run_models.py --profile two_month
python -m pytest tests -q                                       148 passed
```

The first pass of `run_experiments.py` stopped at E5 (`sample_id mismatch`); after the fix the chain ran through. Notebooks 05, 06 and 07 were re-executed. The earlier outputs were kept aside before the run and compared.

### Selection

Every family's selected configuration now uses the log-ratio target (five families used another target under the pooled MAE). Tuned families: XGBoost, LightGBM, CatBoost, SVR, AdaBoost, random forest. Chosen: linear regression, log-ratio target, lookback 14, w = 0.4; `models/final_model.joblib` and `models/model_card.json` replaced (34,983 fit windows). The rolling engine reproduces the new final prediction file row by row (validation 91.41, test 265.76, largest difference 0.005). Removed prediction files of earlier candidates: `ada_relative_L7_input`, `final_linear_relative_L7_input_w0.4`, `knn_delta_L14_input`, `lgbm_raw_L14_input`, `linear_relative_L7_input`, `tree_relative_L28_input`; new: `ada_logratio_L28_input`, `final_linear_logratio_L14_input_w0.4`, `knn_logratio_L14_input`, `lgbm_logratio_L14_input`, `linear_logratio_L14_input`, `tree_logratio_L28_input`.

### Headline

| | Validation | Test | Two-month check |
|---|---:|---:|---:|
| Final MAE (baseline A) | 91.41 (108.58) | 265.76 (322.98) | |
| Typical category, seen / held out | +9.9% / +8.8% | +14.2% / +13.5% | +11.8% / +9.9% |
| 90% interval, seen | +3.8% to +21.1% | −1.7% to +32.8% | |
| Pooled, seen / held out | +16.8% / +9.6% | +17.6% / +19.4% | +11.1% / +11.6% |
| Categories beating A, seen / held out | 75.3% / 71.1% | 91.0% / 91.4% | 90.2% / 88.6% |
| Worst week | −44.2% (2020-01-18) | −18.7% (2020-02-01) | |

The previous selection (relative target, lookback 7) scored +20.5% / +6.6% pooled on validation, +6.7% / +18.0% on test, −88.9% in its worst week and −9.9% on the two-month check.

### Ablations under the new base

| Arm | Validation MAE | Test MAE |
|---|---:|---:|
| base (final configuration) | 91.41 | 265.76 |
| purchase only (E2) | 108.55 | 290.26 |
| with category identity (E3) | 101.66 | 240.67 |
| lookback 7 / 28 (E4) | 111.50 / 94.63 | 277.65 / 262.42 |
| raw / relative target (E7) | 505.62 / 103.20 | 585.73 / 279.72 |

## Selection back on the pooled MAE, 6 December 2026

The typical-category score was introduced after the test weeks had been scored and changed the final model, so the selection rule fixed before the test is restored. The configuration of the previous section is kept as a sensitivity analysis.

### What changed

| File | Change | Why |
|---|---|---|
| `config/product_home.yaml` | `modelling.selection_metric: mae_seen` | the pooled MAE on seen categories, the rule used before the test |
| `src/demandlens/evaluation/ablation.py` | `EXPERIMENT_BASE` back to linear, relative target, lookback 7, shrink 0.4; E7 arms ordered raw, log-ratio, relative | the base arm is the final model again; the last E7 arm is the final configuration's target, which `metrics.json` reports |
| `reports/tables/product_home/sensitivity_avg_rel/` | tables, model card and test metrics of the typical-category selection, copied before the rerun | sensitivity analysis |
| code and tests | comments and docstrings added on 6 December removed | project rule |

Kept: the rolling fit of the ablation arms, the clip-before-shrink order, the typical-category and smartphone columns, `selection_bootstrap.csv`, the E5 cell matching and the two-month check.

### Commands

```
python scripts/train_all.py                                     run_models.py (687 s stage 1, 968 s in all) then run_shrink.py
python scripts/run_experiments.py
python scripts/export_figures.py                                (feature_importance.csv deleted first)
python reports/experiment_logs/m6/stability_by_origin.py
python scripts/run_experiments.py --split test --overwrite
python reports/experiment_logs/m6/append_e1_entries.py
python reports/experiment_logs/m6/test_interval_coverage.py
python scripts/experiments/product_home/run_models.py --profile two_month
python scripts/run_experiments.py --only E7                     after reordering the E7 arms
python scripts/run_experiments.py --split test --overwrite      again, for the same reason
python reports/experiment_logs/m6/append_e1_entries.py
python reports/experiment_logs/m6/test_interval_coverage.py
python -m pytest tests -q                                       148 passed
```

Notebooks 05, 06 and 07 were re-executed.

### Checks

- Every MAE in `cv_summary.csv`, `cv_all_configs.csv`, `e6_tuning_results.csv`, `test_summary.csv`, `shrink_cv.csv`, `shrink_test.csv` and the two-month tables equals the run of the section "Re-run after removing the `all` event set"; only the new columns were added. `models/final_model.joblib` is byte-for-byte that file and the prediction files in `reports/predictions/` are identical to it.
- E1, E5, `error_by_*.csv`, `origin_spread.csv`, `prediction_interval*.csv`, `stability_by_origin.csv`, `feature_importance.csv` and `tree_rules.csv` equal the earlier files, apart from the new `avg_rel_improve_vs_A` column. The E2, E3, E4 and E7 arms reproduce the rolling-refit table of the section "Ablations refit like the model selection".

### Headline

| | Validation | Test | Two-month check |
|---|---:|---:|---:|
| Final MAE (baseline A) | 88.31 (108.58) | 298.73 (322.98) | |
| Pooled, seen / held out | +20.5% / +6.6% | +6.7% / +18.0% | −9.9% / −4.0% |
| 90% interval, pooled, seen | −5.8% to +45.6% | −9.0% to +24.4% | |
| Typical category, seen / held out | +6.7% / +5.4% | +12.0% / +12.2% | −0.5% / −2.1% |
| Categories beating A, seen / held out | 71.9% / 71.1% | 75.9% / 78.1% | 39.9% / 42.1% |
| Worst week | −54.7% (2019-12-07) | −88.9% (2020-02-01) | |

### Ablations, rolling refit

| Arm | Validation MAE | Test MAE |
|---|---:|---:|
| base (final configuration) | 88.31 | 298.73 |
| purchase only (E2) | 104.43 | 335.13 |
| with category identity (E3) | 113.99 | 228.65 |
| lookback 14 / 28 (E4) | 103.20 / 100.89 | 279.72 / 268.94 |
| raw / log-ratio target (E7) | 406.51 / 111.50 | 597.30 / 277.65 |

### Sensitivity

Under the typical-category score the final model would be linear, log-ratio target, lookback 14, w = 0.4: validation 91.41, test 265.76, worst weeks −44.2% and −18.7%, +11.8% / +9.9% typical on the two-month check (previous section; files in `reports/tables/product_home/sensitivity_avg_rel/`).

## Month feature removed, 6 December 2026

### What changed

- `cal_target_month` was removed from `src/demandlens/features/build_features.py` (feature list and window builder). With five months of data each month occurs once, so the unpenalised linear model used it as a time index and extrapolated it. Without it the previous final model (linear, relative target, lookback 7, w = 0.4) is 15.8% worse than baseline A on seen categories in validation and 4.6% worse on test, against +20.5% and +6.7% with it.
- `EXPERIMENT_BASE` in `src/demandlens/evaluation/ablation.py` is now the new final configuration: linear, log-ratio target, lookback 14, shrink 0.2. `E7_TARGETS` is raw, relative, log-ratio, so the last arm is the final target.
- The removal was decided after the test weeks had been scored.

### Commands

```
python scripts/train_all.py
python scripts/run_experiments.py
python scripts/export_figures.py
python reports/experiment_logs/m6/stability_by_origin.py
python scripts/run_experiments.py --split test --overwrite
python reports/experiment_logs/m6/append_e1_entries.py
python reports/experiment_logs/m6/test_interval_coverage.py
python scripts/experiments/product_home/run_models.py --profile two_month
python -m pytest tests -q                                       148 passed
```

Notebooks 05, 06 and 07 were re-executed.

### Selection

Pooled MAE on seen categories, as before. None of the 210 unshrunk configurations beats baseline A in validation; the lowest CV MAE among them is the tuned AdaBoost model (log-ratio target, lookback 28, −5.1% / −7.2%). After shrinkage the chosen pair is linear regression, log-ratio target, lookback 14, w = 0.2. The next best family, LightGBM with w = 0.1, gains 3.0% in validation.

### Headline

| | Validation | Test | Two-month check |
|---|---:|---:|---:|
| Final MAE (baseline A) | 102.65 (108.58) | 306.87 (322.98) | |
| Pooled, seen / held out | +6.0% / +2.1% | +4.9% / +6.7% | +5.4% / +5.8% |
| 90% interval, pooled, seen | −1.4% to +21.0% | −0.4% to +12.5% | |
| Typical category, seen / held out | +2.9% / +3.0% | +5.7% / +5.1% | +6.2% / +5.4% |
| Categories beating A, seen / held out | 69.6% / 71.1% | 90.6% / 86.7% | 91.5% / 87.9% |
| Worst week | −7.5% (2020-01-04) | −32.3% (2020-02-01) | |

### Ablations, rolling refit

| Arm | Validation MAE | Test MAE |
|---|---:|---:|
| base (final configuration) | 102.65 | 306.87 |
| purchase only (E2) | 105.98 | 317.79 |
| with category identity (E3) | 102.18 | 287.48 |
| lookback 7 / 28 (E4) | 106.75 / 102.08 | 308.70 / 306.05 |
| raw / relative target (E7) | 282.55 / 110.37 | 439.60 / 322.44 |

### Sensitivity

Rerun without the month feature with `modelling.selection_metric: avg_rel_imp_A_seen`: the selection picks linear, log-ratio target, lookback 14, w = 0.4. Validation 105.15 (+3.2%), test 291.97 (+9.6%), worst weeks −15.2% and −74.5%, +11.6% / +9.6% typical on the two-month check. The files in `reports/tables/product_home/sensitivity_avg_rel/` were replaced by this run (selection tables, model card, E1, stability and two-month tables; no ablations).

## Reporting fixes, 6 December 2026

No model was trained and no split was scored.

### What changed

| File | Change | Why |
|---|---|---|
| `scripts/run_experiments.py`, `models/metrics.json` | the `note` now reads "test-split evaluation; the test weeks were scored more than once during development (change log in docs/evaluation_protocol.md)"; `metrics.json` was edited in place, `generated_at` and every number are unchanged | the old note said the test had been run once after the freeze, which the change log contradicts |
| `reports/experiment_logs/m6/stability_by_origin.py` | the reference is no longer hard-coded to the random forest; it is the best other family on the CV whose CV-chosen shrink weight is above 0 (now LightGBM, raw target, lookback 14, w = 0.1) | the random forest's CV-chosen weight became 0 after the month feature was removed, so its column repeated baseline A |
| `reports/tables/stability_by_origin.csv` | regenerated; the final-model and baseline-A columns are identical to the previous file, the reference column is new | as above |
| `docs/evaluation_protocol.md` | the five update sections and the audit note were merged into *Current results*, *Known limitations of the current configuration* and a *Change log*; statements that no longer held (test scored once, no negative forecast, E3 fitted on 11,960 rows) were corrected | a reader had to go through four superseded versions to find the current result |

`reports/tables/product_home/sensitivity_avg_rel/stability_by_origin.csv` was not regenerated: the prediction files of that run have been replaced, so its reference column (random forest, w = 0) still repeats baseline A. The protocol says so.

### Commands

```
python reports/experiment_logs/m6/stability_by_origin.py
```

LightGBM's worst weeks, all categories: −5.1% (2019-12-07) in validation and −0.4% (2020-02-08) on test, against −7.5% and −32.3% for the final model.
