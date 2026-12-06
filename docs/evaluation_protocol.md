# M3 category and time split protocol

> **Historical record (two-month data).** This document describes the October-November 2019 table
> (61 days) used before the data was extended. The current five-month dataset (October 2019 -
> February 2020, 152 days), its time split and the model results are in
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

M3's sections above fix category selection and the time split for the candidate daily sources. This part fixes what is measured, on which grid, and which comparisons are run. The two parts are frozen together by M1.

## Delivered pipeline and evaluation grid

The reported numbers come from the product-home aggregation, not from the candidate sources listed in the M3 part. Its grid is fixed as follows.

| Stage | Origins (last input day) | Target window | Categories | Samples |
|---|---|---|---:|---:|
| Validation | 2019-11-30, 2019-12-07, 2019-12-14, 2019-12-21, 2020-01-04, 2020-01-11, 2020-01-18 | origin+1 to origin+7 | 427 | 2,989 |
| Test | 2020-02-01, 2020-02-08, 2020-02-15, 2020-02-22 | origin+1 to origin+7 | 427 | 1,708 |

The 2019-12-28 origin produces no rows: its target window covers 2020-01-02, which carries zero purchase events in every category while views stay at their ordinary level, so the date is treated as unknown and the window is dropped. Seven validation origins remain, and their targets end on 2020-01-25, strictly before the first test origin. Training targets end strictly before the first validation origin. Every category appears on every origin of its split, so the grid is balanced and each cell carries equal weight.

Model choice, target transform, lookback and shrink weight are decided on validation only. The test grid is scored once, after this protocol is frozen, and recorded in models/metrics.json.

## Metric definitions

One cell is one category over one seven-day window; the unit is a purchase event count.

- MAE is the mean absolute error over the pooled cells. RMSE is its quadratic counterpart and is reported alongside because it reacts to the heavy tail. WAPE is the sum of absolute errors divided by the sum of actual events, so it is scale free and does not let a few large categories dominate.
- improvement_vs_A is 1 − MAE / MAE_A, where baseline A forecasts last week's seven-day total. improvement_vs_B uses baseline B, the mean weekly purchases over the arm's input window: one week at lookback 7, two at 14 and four at 28. At lookback 7 baseline B equals baseline A by construction, so improve_vs_A and improve_vs_B coincide in E2, E3, E5 and E7; only E4 separates them, and the two columns are never mixed across lookbacks.
- Per category, MAE is averaged over the origins of the split, and error_share is that category's summed absolute error divided by the summed absolute error of all categories. error_share therefore sums to one and identifies which categories dominate the total.
- share_cats_beating_A is the fraction of categories whose mean absolute error is below baseline A's on the same cells. median_cat_improve_vs_A is the median of the per-category 1 − error / baseline error. Both are reported because pooled MAE can improve while most categories do not.
- Every metric is computed from raw forecasts. No reported number depends on clipping: no entry produced a negative forecast on the validation split, so the implementation's clip flag never changes a value there.
- Predictions, baselines and the model share one scoring function, so a baseline and a model are never scored by different code paths.

## Experiment design

Each controlled arm changes exactly one switch on the base configuration and is otherwise identical. The base configuration is the final configuration: product-home source, eligible candidate set, linear model, relative target, shrink weight 0.4 towards last week, input-window events, behavioural features on, category identity off, lookback seven, seed 42. Every arm is trained once, on windows whose target ends before the first validation origin, and scored on the validation grid; deltas are taken against the first arm of its own experiment. The model selection behind E1 refits at every validation origin instead, so the two blocks are not one series (see the update of 6 December below).

| ID | Question | Switch | Arms |
|---|---|---|---|
| E1 | How do the model families compare with both baselines? | none; each entry keeps the configuration M5 recorded | Nine model families, baselines A and B, and the final configuration |
| E2 | Does behavioural history help beyond purchases? | use_behavior | purchase_only versus with_behavior |
| E3 | Does category identity help beyond category-level history? | use_category | without_category versus with_category |
| E4 | Which lookback is adequate? | lookback | 7, 14 and 28, compared on their common sample |
| E5 | Where does the error sit? | not an ablation | Per-category table over all 427 categories |
| E7 | Does the target transform matter? | target | raw versus relative |

E6 covers hyperparameter tuning and belongs to M5, so it is not repeated here. E4 reports n_available per arm next to the clamped common sample, because a longer lookback leaves fewer origins available and the comparison must not hide that. E1 reports the configuration name of every entry rather than pooling differently configured models.

E3 exercises identity only for the 299 fitted categories: a held-out category carries no identity the model could have learned, so the arm asks whether seen categories are better served by their own offsets. It runs on the base configuration, an unpenalised linear model shrunk towards last week, so what it measures is 299 identity columns fitted on 11,960 training windows, not the value of category identity in general.

Error analysis and interpretation follow the same grid. Errors are grouped by weekday and by category size; size bands use the fixed edges 1, 10, 100 and 1000 purchases applied to each category's mean weekly level, so a bucket is set by the scale of the category rather than by how many categories fall into it. The weekday table collapses to a single row because the grid fixes every origin on a Saturday and every target on a Sunday, which is itself the answer. Prediction intervals leave one origin out: residual quantiles come from the remaining origins and coverage is measured on the held-out one, repeated over all origins. The band is the residual quantile of the same rows, so its in-sample coverage equals the nominal level by construction; that column is not reported, only the held-out coverage. Interpretation uses permutation importance on a fixed sample of 800 rows with seed 42, and the rules of the fitted decision tree, which is fitted on training windows only, with thresholds returned to count units.

Freeze status. These sections are supplied by M6 and describe code that has already run on the validation grid. M1 merges them with the M3 part and decides the freeze; no test result, final count or conclusion is asserted here.

## Update of 6 December 2026

The final configuration and the event definition changed after the audit below, so the M6 tables were regenerated.

- **Event labels are causal.** Since 4 December `detect_site_events` compares each day with the median of the previous 15 days, shifted by one day, so a label uses only earlier days. The centred-window issue described in the audit no longer exists in the code.
- **The `all` event set is out of model selection.** `run_models.py` no longer tunes with `events="all"` and `run_shrink.py` drops any `all` configuration before choosing per-family candidates. `EVENT_SETS["all"]` still exists for explicit experiments, but no table in `reports/` uses it. LightGBM's selected configuration is now `lgbm_raw_L14_input`. The final choice did not change: linear regression, relative target, lookback 7, shrink weight 0.4, and `models/final_model.joblib` is byte-for-byte identical.
- **The base arm is the final configuration.** E2, E3, E4 and E7 now change one switch on linear, relative target, shrink 0.4; E7 compares raw with relative. Permutation importance uses the same base without shrinkage, and the decision-tree rules keep the log-ratio target so that leaf values remain multipliers.
- **Validation and test were scored again.** Validation tables in `reports/tables/`, test tables in `reports/tables/test/`, `models/metrics.json`, the interval coverage table and the per-origin stability table `reports/tables/stability_by_origin.csv` (produced by `reports/experiment_logs/m6/stability_by_origin.py`). The test grid was rescored once because the protocol changed; the earlier test numbers (final 299.79, +7.18%) belong to the superseded configuration.
- **Two fitting schemes.** The same final configuration scores 88.31 on validation when it is refit at every origin (E1) and 236.76 when it is fitted once on targets before 30 November (base arm of E2–E7), against 108.58 for baseline A. Ablation deltas are comparable with each other but not with E1.

Headline after the update: validation MAE 88.31 against 108.58 for baseline A (+18.67%), test MAE 298.73 against 322.98 (+7.51%). The gain is unstable: the test week from 2 February is 88.9% worse than baseline A, and on the two-month robustness check the final model is 9.9% worse on seen categories. The random forest with a log-ratio target, lookback 28 and shrink 0.1 is the steadier reference (validation +0.8%, test +3.5%, worst week −9.2%).

The audit note below is kept as the record of the earlier configuration (linear, log-ratio target, shrink 0.1, centred labels). Its numbers, and `audit_checks.py`, describe that state and are not reproduced by the current code.

## Post-freeze audit note

This section records what was checked after the numbers above were produced. It changes no arm and no reported value; it corrects two statements made earlier in this document and adds the evidence a reader needs to judge the results.

### Corrections to the sections above

- **Clipping.** `predict_rows` clips forecasts at zero before scoring, so all reported forecasts are non-negative by construction, not as an observation about the model. On the validation split the minimum reported forecast is exactly 0.00, i.e. the clip bound is active and some unclipped outputs are negative. The sentence in *Metric definitions* that no entry produced a negative forecast should be read in that light.
- **E3 row count.** The 299 identity columns are fitted on the training windows, 11,960 rows (299 categories × 40 windows), not on the 2,989 cells of the validation grid. The 2,989 figure is the size of the grid the arm is scored on.

### Design matrix of the base arm

Base configuration, lookback 7, 20 feature columns, 11,960 fit rows.

- Seven columns are constant on the fit rows: `purchase_prev7_total`, `purchase_trend`, `views_prev7_total`, `views_trend`, `cart_prev7_total`, `cart_trend`, `purchase_wow_ratio`. Two further columns of the same matrix are constant, `cal_target_holiday` and `ev_input_promo_days_prev7`, so 9 of the 20 columns carry no within-sample variation.
- Two exact linear dependencies hold for every window and every lookback: `purchase_last14_total ≡ purchase_last7_total + purchase_prev7_total` and `purchase_last7_avg ≡ purchase_last7_total / 7`. Maximum absolute deviation over the fit rows is 0.0; the identities follow from how the input window is built.
- Dropping the nine constant columns leaves 11; two singular values are exactly zero; rank is 9 of 11 and the condition number is 1.9 × 10^16.

Consequence. The linear arm is an unpenalised least-squares fit on a rank-deficient design, so its coefficients are not identified: the solver returns the minimum-norm solution, predictions are reproducible, individual coefficients are not separable, and the permutation-importance ranking of the collinear columns inherits the ambiguity. Every reported MAE, RMSE and WAPE is a function of predictions only and is unaffected. Coefficient-level readings in the interpretation section describe one particular solution, not an effect size.

### Sensitivity of the event flags

`detect_site_events` classifies each day against a 15-day median centred on that day, so the label of day *d* uses d−7 … d+7. The label reaches the model as an input feature (`ev_input_promo_days_last7`, `ev_input_promo_days_prev7`); a window whose input ends on the origin therefore uses labels computed from up to origin+7, days that fall inside its own target window.

Three runs of the same base arm, differing only in how the promo labels are produced, on the same validation grid of 2,989 cells:

| Promo labels | MAE | Median error | Max error | Promo days |
|---|---:|---:|---:|---:|
| Centred 15-day window (shipped) | 122.41 | 11.69 | 39,792 | 16 |
| Trailing 15 days only | 412.41 | 30.59 | 183,723 | 31 |
| No promo labels (outage imputation kept) | 1,230.99 | 75.35 | 587,125 | 0 |

The target is a log-ratio, so one unit of residual in log space multiplies the forecast by *e*; that is why the spread between the rows is large rather than proportional. The second row is the same arm without the forward-looking part of the definition; the third is the same arm with the flag carrying no information. Both are reported as sensitivity, not as replacements: the numbers in the sections above were produced with the shipped definition, and any claim in the report that the event flags help should be read against this table. Note also that turning the event switch off also turns off outage imputation, so this table isolates the flags by holding imputation fixed.

`EVENT_SETS["all"]` additionally contains `ev_target_promo_days`, a count taken inside the target window itself. One entry in the E1 table carries that switch: `lgbm_raw_L14_all`, recorded with the other model families. Its MAE is reported with its configuration name so the row can be recognised, and it must not be read as a model-family result: the column it uses is a property of the week being forecast. The switch should stay off everywhere else.

### Deployment artefact versus evaluated configuration

`models/model_card.json` records `training_period.target_end` 2020-02-29 and 37,076 training windows: the artefact behind the product home is refitted on the full five months, validation and test weeks included, and its event table contains dates such as 2020-02-12 … 2020-02-17 produced by the centred window. The evaluated configuration is the same family fitted only on windows whose target ends before 2019-11-30. The validation MAE of the final model (104.96 at the time of the audit, 88.31 after the update of 6 December) therefore describes the evaluated fit and not the deployed one, and the deployed model's own error is not measured anywhere in this document. Refitting on all available data is the right choice for a live product; the two must not be reported as one number.

### Reproduction

The three counterfactual runs and the matrix diagnostics are reproducible from `reports/experiment_logs/m6/audit_checks.py` with the project virtual environment; each run retrains the base arm and scores the validation grid, and the script prints the tables above.
