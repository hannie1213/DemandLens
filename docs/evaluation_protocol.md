# M3 category and time split protocol

> **Two parts.** The M3 part (category selection and time split) describes the October-November
> 2019 table (61 days) used before the data was extended, and is kept as a historical record. The
> M6 part describes the evaluation of the current five-month product-home data (October 2019 -
> February 2020, 152 days): the grid, the metrics, the experiments, the current results and a
> change log. Data preparation and model selection are in
> [data_processing_product_home.md](data_processing_product_home.md) and the README.

## Confirmed comparison arrangement

On 20 November 2026, the user confirmed M1's arrangement to retain both 10-category and 20-category candidates and compare them after models are available. Neither count is the final choice. This confirmation does not assert approval of every threshold or date. The full protocol freeze remains pending. Model comparisons belong to M5/M6; final category count must be chosen using validation results before final test evaluation.

## Development-only category selection

Primary selection uses 2019-10-01 through 2019-10-31. Cosmetics selection uses 2019-10-01 through 2019-11-30. Eligibility requires complete observed development dates, at least seven purchase events and no conflicting nonempty category codes. Anonymous IDs remain eligible. There are 471 and 380 eligible categories respectively.

Eligible IDs are purchase-ranked with numeric-ID tie breaking and divided into equal-count activity thirds. The 10-category candidate takes 6/3/1 from high/middle/low thirds; the 20-category candidate takes 12/6/2. These numeric thresholds and quotas are implementation rules, not assignment-specified constants or proven optimal settings. No held-out values or gaps decide membership.

| Source | Candidate count | Development purchase coverage | Expected rows | Observed rows | Unknown dates | Daily export |
|---|---:|---:|---:|---:|---:|---|
| Primary | 10 | 62.82% | 610 | 610 | 0 | daily_category.csv |
| Primary | 20 | 71.01% | 1,220 | 1,220 | 0 | daily_category_top20.csv |
| Cosmetics | 10 | 24.37% | 1,520 | 1,449 | 71 | withheld |
| Cosmetics | 20 | 36.65% | 3,040 | 2,969 | 71 | withheld |

Coverage uses all development purchase events in the same source as denominator. Candidate IDs are in config/config.yaml under m3.sources.<source>.variants. Primary-only root split/categories aliases are omitted. Default_count 10 is a convenience view only, not the selected winner. The top20 filenames identify candidate size, not a pure popularity-top-20 rule.

## Calendar contract

Observed zero counts are valid; absent category-days are unknown. Only confirmed_zero evidence with a reference and reviewer may justify zero filling. No unknown is exported as a blank count in a daily-contract table. Cosmetics daily exports are withheld for both candidates. Both have the same 71 unresolved dates for ID 1487580007189447609, listed once in gap_review_cosmetics.csv. The run manifest contains each candidate's unknown-day map and window feasibility. That metadata is not a training daily table. Source evidence is needed to recover a complete cosmetics daily output. Do not replace a category based on later availability.

## Time splitting

Origin t is the last input day. The target spans t+1 through t+7. A training target must end strictly before the first validation origin; a validation target must end strictly before the first test origin. Categories share a weekly evaluation grid within each source. Test targets do not overlap. Exclude any input or target interval that includes an unknown day. Unknown-day exclusion is required by assignment section 3.7.

| Source | First validation origin | First test origin | Last test origin | Last data date |
|---|---|---|---|---|
| Primary | 2019-10-31 | 2019-11-14 | 2019-11-21 | 2019-11-30 |
| Cosmetics | 2019-11-30 | 2019-12-31 | 2020-02-18 | 2020-02-29 |

Both candidate sizes use the same source-specific dates and rules. split_by_time accepts one source profile and that candidate's unknown-day map. It returns positional partitions, not features or model scores. M4 owns actual window/feature generation; M1 owns integration. Primary two-month history yields no 28-day training samples under these rules and does not meet the formal four-month requirement. Cosmetics does not replace missing primary months.

## Scope of handoff

M3 supplies candidate tables, contract-compliant primary daily data, quality results, gap metadata, split code and M3 tests. It does not supply fitted models, metrics, comparative model conclusions, feature files or PPT. Final count, full protocol freeze, source gaps and actual identity/Git evidence are not fabricated.


## Interface constraints

Cosmetics metadata must be passed with cfg['m3']['sources']['cosmetics']['split']; primary metadata uses cfg['m3']['sources']['multi_store']['split']. Every metadata row contains dataset matching split.dataset. The splitter rejects missing or mismatched source identity. Prediction origins are last input days, not first target days. The primary first validation target day is 2019-11-01, following origin 2019-10-31.

A null candidate output_file means no published daily-contract input exists. Check readiness before downstream work or use read_candidate_daily, which raises a clear ValueError for unavailable data. Manifest audit metadata must not be read as a daily table. Preparation configuration retains m3.sources; an unrelated runtime-only configuration cannot supply omitted preparation settings.

The one-week primary validation span is insufficient for strong tuning conclusions, even with multiple categories. The 28-day primary training case has zero samples. The project lead must decide whether to obtain more history or authorize a restricted preliminary scope. No such decision is assumed here.


# M6 metric and experiment protocol

M3's sections above fix category selection and the time split for the two-month candidate sources. This part fixes what is measured on the five-month product-home data, on which grid, and which comparisons are run. It also records the current results, the known limitations of the current configuration, and every change since the first test run (*Change log*). The commands and full output of each run are in `reports/experiment_logs/m6/run_log.md`.

## Delivered pipeline and evaluation grid

The reported numbers come from the product-home aggregation, not from the candidate sources listed in the M3 part. Its grid is fixed as follows.

| Stage | Origins (last input day) | Target window | Categories | Samples |
|---|---|---|---:|---:|
| Validation | 2019-11-30, 2019-12-07, 2019-12-14, 2019-12-21, 2020-01-04, 2020-01-11, 2020-01-18 | origin+1 to origin+7 | 427 | 2,989 |
| Test | 2020-02-01, 2020-02-08, 2020-02-15, 2020-02-22 | origin+1 to origin+7 | 427 | 1,708 |

The 2019-12-28 origin produces no rows: its target window covers 2020-01-02, which carries zero purchase events in every category while views stay at their ordinary level, so the date is treated as unknown and the window is dropped. Seven validation origins remain, and their targets end on 2020-01-25, strictly before the first test origin. Training targets end strictly before the first validation origin. Every category appears on every origin of its split, so the grid is balanced and each cell carries equal weight.

Model choice, target transform, lookback and shrink weight are decided on validation only. The test grid is scored by `scripts/run_experiments.py --split test` and recorded in `models/metrics.json`. It was meant to be scored once; it was scored again after each change in the change log, and some of those changes were decided after test results had been seen, so the test numbers are not a fully independent check.

## Metric definitions

One cell is one category over one seven-day window; the unit is a purchase event count.

- MAE is the mean absolute error over the pooled cells. RMSE is its quadratic counterpart and is reported alongside because it reacts to the heavy tail. WAPE is the sum of absolute errors divided by the sum of actual events, so it is scale free and does not let a few large categories dominate.
- improvement_vs_A is 1 − MAE / MAE_A, where baseline A forecasts last week's seven-day total. improvement_vs_B uses baseline B, the mean weekly purchases over the arm's input window: one week at lookback 7, two at 14 and four at 28. At lookback 7 baseline B equals baseline A by construction, so the two columns coincide for any lookback-7 arm; for the lookback-14 final configuration improve_vs_B compares with the two-week average. Each arm is compared with the B of its own lookback, and the two columns are never mixed across lookbacks.
- Per category, MAE is averaged over the origins of the split, and error_share is that category's summed absolute error divided by the summed absolute error of all categories. error_share therefore sums to one and identifies which categories dominate the total.
- avg_rel_improve_vs_A is 1 − AvgRelMAE: each category's MAE over its own cells divided by baseline A's MAE on the same cells, averaged geometrically over categories (Davydenko & Fildes, 2013). Every category weighs the same whatever its size, so it reads as the improvement for the typical category; categories where either MAE is zero are left out. It is reported next to the pooled MAE (`avg_rel_imp_A_seen` in the product-home tables). The model is selected on the pooled MAE on seen categories (`mae_seen`); selection on the typical-category score is reported as a sensitivity analysis.
- Uncertainty is a 90% two-way bootstrap (2,000 draws, seed 42) that resamples categories and origins independently and weighs each cell by the product of the two counts (`bootstrap_improvement`, Owen 2007); paired differences between two forecasts use the same draws (`reports/tables/product_home/selection_bootstrap.csv`). The intervals describe the chosen candidate; they do not account for the choice among candidates.
- share_cats_beating_A is the fraction of categories whose mean absolute error is below baseline A's on the same cells. median_cat_improve_vs_A is the median of the per-category 1 − error / baseline error. Both are reported because pooled MAE can improve while most categories do not.
- Forecasts are clipped at zero before scoring (`predict_rows` in `models/train.py`, and `run_models.run_cv`), so every reported forecast is non-negative by construction. Some arms reach the bound: the LightGBM, SVR and XGBoost prediction files contain forecasts of 0.00. The final configuration does not (minimum 0.01): with a log-ratio target the unclipped forecast is above −1 (`expm1`), so the clip can change one of its forecasts by less than one event.
- Predictions, baselines and the model share one scoring function, so a baseline and a model are never scored by different code paths.

## Experiment design

Each controlled arm changes exactly one switch on the base configuration and is otherwise identical. The base configuration is the final configuration: product-home source, eligible candidate set, linear model, log-ratio target, shrink weight 0.2 towards last week, input-window events, behavioural features on, category identity off, lookback fourteen, seed 42. It follows the final model whenever that changes (see the change log). Every arm is fitted the way the model selection behind E1 was fitted (`fit_scheme="rolling"`): a new fit before every validation origin on the windows whose target ends before it, and one fit before the first test origin for all four test weeks. Deltas are taken against the first arm of its own experiment. The base arm therefore reproduces the final model's E1 row (validation 102.65, test 306.87), so E1/E5 and E2–E7 describe the same model.

| ID | Question | Switch | Arms |
|---|---|---|---|
| E1 | How do the model families compare with both baselines? | none; each entry keeps the configuration M5 recorded | Nine model families, baselines A and B, and the final configuration |
| E2 | Does behavioural history help beyond purchases? | use_behavior | purchase_only versus with_behavior |
| E3 | Does category identity help beyond category-level history? | use_category | without_category versus with_category |
| E4 | Which lookback is adequate? | lookback | 7, 14 and 28, compared on their common sample |
| E5 | Where does the error sit? | not an ablation | Per-category table over all 427 categories |
| E7 | Does the target transform matter? | target | raw, relative and log-ratio |

E6 covers hyperparameter tuning and belongs to M5, so it is not repeated here. E4 reports n_available per arm next to the clamped common sample, because a longer lookback leaves fewer origins available and the comparison must not hide that. E1 reports the configuration name of every entry rather than pooling differently configured models.

E3 exercises identity only for the 299 fitted categories: a held-out category carries no identity the model could have learned, so the arm asks whether seen categories are better served by their own offsets. It runs on the base configuration, so what it measures is 299 identity columns added to an unpenalised linear model at every rolling fit, not the value of category identity in general.

Error analysis and interpretation follow the same grid. Errors are grouped by weekday and by category size; size bands use the fixed edges 1, 10, 100 and 1000 purchases applied to each category's mean weekly level, so a bucket is set by the scale of the category rather than by how many categories fall into it. The weekday table collapses to a single row because the grid fixes every origin on a Saturday and every target on a Sunday, which is itself the answer. Prediction intervals leave one origin out: residual quantiles come from the remaining origins and coverage is measured on the held-out one, repeated over all origins. The band is the residual quantile of the same rows, so its in-sample coverage equals the nominal level by construction; that column is not reported, only the held-out coverage. Interpretation uses permutation importance for the three course models (KNN, decision tree, random forest) on a fixed sample of 800 rows with seed 42, and the rules of the fitted decision tree with a log-ratio target, so that leaf values remain multipliers, and thresholds returned to count units. Both use the base configuration without shrinkage and explain one model per family, fitted once on the windows whose target ends before 30 November 2019, not the rolling fits.

## Current results

Final model: `forecast = last week + 0.2 x (linear regression, log-ratio target, lookback 14, input-window promotion counts − last week)`, selected on the pooled MAE on seen categories. All 427 categories: validation MAE 102.65 against 108.58 for baseline A (+5.46%), test 306.87 against 322.98 (+4.99%).

Seen / held-out categories, pooled (90% bootstrap interval) and typical category:

| | Validation | Test | Two-month check |
|---|---|---|---|
| Pooled | +6.0% (−1.4 to +21.0) / +2.1% (−0.9 to +6.6) | +4.9% (−0.4 to +12.5) / +6.7% (−0.7 to +14.1) | +5.4% / +5.8% |
| Typical category | +2.9% / +3.0% | +5.7% / +5.1% | +6.2% / +5.4% |
| Categories beating last week | 69.6% / 71.1% | 90.6% / 86.7% | 91.5% / 87.9% |

Worst weeks, all categories: −7.5% (origin 2020-01-04) and −32.3% (origin 2020-02-01, the lowest-volume test week). The runner-up shrunk candidate, LightGBM with a raw target, lookback 14 and w = 0.1, gains less (+3.0% in validation and +4.0% on test, pooled, seen categories), but its worst weeks are −5.1% and −0.4% (`reports/tables/stability_by_origin.csv`). Smartphones carry 32.8% of the validation error and 51.2% of the test error. On the test weeks baseline B with a 28-day lookback beats baseline A by 25.5% on seen categories, more than the final model, and several unshrunk models score higher too; in validation the same baseline is 60.6% worse than baseline A.

Ablations, rolling refit (MAE; typical-category improvement over baseline A in brackets):

| Experiment | Validation | Test |
|---|---|---|
| E2 purchases only → + views and cart | 105.98 (+1.5%) → 102.65 (+2.9%) | 317.79 (+2.9%) → 306.87 (+5.6%) |
| E3 without → with category identity | 102.65 (+2.9%) → 102.18 (+2.7%) | 306.87 (+5.6%) → 287.48 (+8.1%) |
| E4 lookback 7 / 14 / 28 | 106.75 (+1.9%) / 102.65 (+2.9%) / 102.08 (+2.9%) | 308.70 (+4.2%) / 306.87 (+5.6%) / 306.05 (+5.6%) |
| E7 raw / relative / log-ratio | 282.55 / 110.37 (+1.8%) / 102.65 (+2.9%) | 439.60 / 322.44 (+5.0%) / 306.87 (+5.6%) |

The behavioural features and the log-ratio target help in both periods. Category identity and a 28-day lookback change the MAE by less than 1% in validation; on test category identity lowers it by 6%. All gains over baseline A are small, and their intervals include zero.

On this data no model beats "same as last week" by a large and steady margin; the best result is a small improvement that varies from week to week.

**Sensitivity: selection on the typical-category score.** With `modelling.selection_metric: avg_rel_imp_A_seen` the selection picks linear, log-ratio target, lookback 14, w = 0.4. All 427 categories: validation 105.15 (+3.2%), test 291.97 (+9.6%). Seen / held out: +3.5% / +1.3% pooled and +3.5% / +4.4% typical in validation, +9.3% / +13.0% pooled and +10.8% / +10.0% typical on test, worst weeks −15.2% (origin 2020-01-04) and −74.5% (origin 2020-02-01), and +11.6% / +9.6% typical on the two-month check. Its selection tables, model card, E1 tables, stability table and two-month table are in `reports/tables/product_home/sensitivity_avg_rel/`; the ablations were not repeated for it. Its stability table was written before the reference column was chosen automatically, so its reference column (random forest, w = 0) repeats baseline A.

## Known limitations of the current configuration

- **The test weeks were looked at.** The idea of shrinking towards last week came partly from inspecting test weeks; the selection score was switched after the test had been scored and then switched back; and the month feature was removed after the test had been scored. Each change was rescored on test (change log), so the test numbers are not a fully independent check.
- **Design matrix.** At lookback 14, `cal_target_holiday` is 0 in every window (the five-month runs pass no holidays), and `purchase_trend` equals `purchase_wow_ratio` − 1 in every window, because both are computed from the same two weekly counts with matching zero handling. In raw counts `purchase_last14_total` = `purchase_last7_total` + `purchase_prev7_total` and `purchase_last7_avg` = `purchase_last7_total` / 7; the model takes log1p of these columns, so they enter as closely related rather than exactly dependent columns. The linear regression is not penalised, so its coefficients are not unique and should not be read as effect sizes. Its forecasts are unique, because every window, the test weeks included, satisfies the same constraints. Permutation importance splits credit among related columns arbitrarily.
- **Deployed versus evaluated model.** `models/model_card.json` records a refit on all 34,983 seen-category windows up to 29 February 2020 whose target does not touch an outage day, the validation and test weeks included. The validation and test scores describe the fits made before each origin, not this artefact, and the deployed model's own error is not measured. Refitting on all data is right for serving; the two must not be reported as one number.
- **Promotion labels.** Since 4 December each day is compared with the median of the previous 15 days only, so a label never reads later days. `EVENT_SETS["all"]` still contains `ev_target_promo_days`, a count taken inside the target week; no reported table uses it, and it should stay off.

## Change log

All 427 categories, MAE against baseline A (108.58 in validation, 322.98 on test). Every configuration before 6 December (5) used `cal_target_month`. Details, commands and checks of each step are in `reports/experiment_logs/m6/run_log.md` under the same dates.

| Date | Change | Final configuration afterwards | Validation | Test |
|---|---|---|---:|---:|
| 4 Dec | Audit of the evaluation layer (below). Promotion labels made causal in the code. | linear, log-ratio, L7, w = 0.1, centred labels (M6 tables not yet regenerated) | 104.96 (+3.3%) | — |
| 5 Dec | First test run under the frozen protocol. | unchanged | 104.96 (+3.3%) | 299.79 (+7.2%) |
| 6 Dec (1) | `all` event set removed from tuning and selection; M6 tables regenerated for M5's final model, selected with causal labels. | linear, relative, L7, w = 0.4 | 88.31 (+18.7%) | 298.73 (+7.5%) |
| 6 Dec (2) | Ablation arms refit at every origin like the model selection; the shrink step clips the inner forecast before blending. | unchanged | 88.31 (+18.7%) | 298.73 (+7.5%) |
| 6 Dec (3) | Selection on the typical-category score. | linear, log-ratio, L14, w = 0.4 | 91.41 (+15.8%) | 265.76 (+17.7%) |
| 6 Dec (4) | Selection back on the pooled MAE; (3) kept as a sensitivity analysis. | linear, relative, L7, w = 0.4 | 88.31 (+18.7%) | 298.73 (+7.5%) |
| 6 Dec (5) | `cal_target_month` removed; the whole chain rerun. | linear, log-ratio, L14, w = 0.2 | 102.65 (+5.5%) | 306.87 (+5.0%) |
| 6 Dec (6) | Reporting only: this document reorganised, the `note` in `models/metrics.json` corrected, the reference column of `stability_by_origin.csv` chosen automatically. | unchanged | 102.65 (+5.5%) | 306.87 (+5.0%) |

Why each change was made:

- **6 Dec (1).** The `all` set counts promotion days inside the target week, which a forecaster does not know. The M6 tables still described the configuration of 4-5 December and no longer matched M5's final model.
- **6 Dec (2).** Under a single fit before 30 November the base arm lost to baseline A by 118% in validation while the same configuration refit at every origin beat it, so E2–E7 described a model that was never selected. `ShrinkToLastWeekRegressor` clipped only after blending, unlike the selection; under the rolling scheme this affected 83 forecasts, all at origin 2020-01-04.
- **6 Dec (3).** The pooled MAE let one category choose the model: smartphones carried about half of the pooled error.
- **6 Dec (4).** The typical-category score was introduced after the test weeks had been scored and changed the final model, so the selection rule fixed before the test was restored.
- **6 Dec (5).** With five months of data each month occurs once, so `cal_target_month` worked as a time index, and the unpenalised linear model extrapolated it into the validation and test weeks. A week-by-week review of the validation weeks, prompted by an outside review, showed that it produced most of the gain of (4): without it, linear, relative target, lookback 7, w = 0.4 is 15.8% worse than baseline A on seen categories in validation and 4.6% worse on test, against +20.5% and +6.7% with it.
- **6 Dec (6).** The `note` in `metrics.json` said the test had been run once. The stability table compared the final model with the random forest at its CV-chosen weight, which became 0 in (5), so that column repeated baseline A; the reference is now the best other family whose CV-chosen weight is above 0 (LightGBM, w = 0.1). No forecast or score changed.

### Audit of 4 December (earlier configuration)

The audit examined the configuration of that time: linear, log-ratio target, lookback 7, shrink 0.1, promotion labels from a 15-day median centred on each day. Its numbers describe that state. `reports/experiment_logs/m6/audit_checks.py` reproduces them from that state, not from the current code.

| Finding | Status now |
|---|---|
| Promotion labels used d−7 … d+7, so input features read days inside the target week | fixed on 4 December: labels use the previous 15 days only |
| `EVENT_SETS["all"]` puts a count from inside the target week into the features; one published E1 entry used it | removed from tuning, selection and every reported table in 6 Dec (1) |
| At lookback 7, 9 of 20 columns were constant and the design had rank 9 of 11 (condition number 1.9 × 10^16) under an unpenalised fit | still applies in a smaller form at lookback 14; see *Known limitations* |
| The deployed model is refitted on all five months, so its own error is not measured | still applies; see *Known limitations* |
| The protocol said no forecast was negative | corrected: forecasts are clipped at zero; see *Metric definitions* |
| E3 was described as fitted on the 2,989 grid cells | corrected: identity columns are fitted on the training windows |

Size of the label leak, same arm and validation grid, differing only in how promotion labels are produced:

| Promo labels | MAE | Median error | Max error | Promo days |
|---|---:|---:|---:|---:|
| Centred 15-day window (then shipped) | 122.41 | 11.69 | 39,792 | 16 |
| Trailing 15 days only | 412.41 | 30.59 | 183,723 | 31 |
| No promo labels (outage imputation kept) | 1,230.99 | 75.35 | 587,125 | 0 |

The target was a log-ratio, so one unit of residual in log space multiplies the forecast by *e*; that is why the rows differ by large factors.
