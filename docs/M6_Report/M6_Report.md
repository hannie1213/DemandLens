# REPORT

## 1. Experimental Setup & Evaluation

This section defines the evaluation design; E6 is covered by M5, and the splits and data tables by M3. Split, evaluation unit and metric are fixed here, because with different choices the same model can get opposite conclusions.

### 1.1 Splitting and evaluation grid

Evaluation uses M3’s time-based splits: partitions are strictly by time, categories of the same day stay in one partition, and each partition’s targets end before the first origin of the next period. Validation and test use non-overlapping 7-day windows spaced 7 days apart; if windows slid by one day, neighbours would share six days of targets, the 2,989 cells would stop being independent evidence, and the bootstrap intervals would be too narrow.

Categories split 7:3 into 299 seen and 128 held-out, giving 2,093 + 896 validation category-weeks and 1,196 + 512 test ones, or 2,989 and 1,708. The grid is balanced: every origin has all 427 categories and every cell weighs the same, so pooled MAE and single-origin MAE check against each other without reweighting. The held-out set tests whether the model still works on newly listed categories with no history.

### 1.2 Metric definitions

Baseline A copies the total purchases of the most recent 7 days as the prediction for the next 7. Baseline B averages the full weeks in the input window, two for L14 and four for L28; for L7 the two coincide, so each arm is compared only with the B that matches its window. A is the rule most often used in operations, B is a naive smoothing that removes single-week noise, and a model must clear both to show its value.

The evaluated models are KNN, decision tree and random forest, and six general models: linear regression, SVR, AdaBoost, XGBoost, LightGBM and CatBoost. E1 compares each family under its own best configuration rather than one fixed window, so no model is pushed down by a badly chosen window; the cost is that differences mix model and configuration, and a rank gap cannot be attributed to the algorithm alone. The final model comes from this selection:

**prediction=last week’s purchases+0.2*(prediction of the log-ratio linear regression-last week’s purchases)**

It shrinks 80% toward “same as last week”, using behavioural features and promotion days in the input window, without the category one-hot; the choice rests on pooled MAE of seen categories in rolling cross-validation with a 14-day window. All later results use this structure.

### 1.3 Evaluation metrics and uncertainty measures

MAE is the main metric, with RMSE and WAPE also reported. Improvement over a baseline is 1 − MAE_model / MAE_baseline, for both A and B. WAPE is undefined where a group’s total is zero, so those cells are left blank rather than filled with zero; MAPE is not used, because many categories have zero-purchase weeks. Predictions are clipped at 0 upstream; training and evaluation use continuous values, rounded only for display.

Pooled MAE is dominated by a few large categories, so three size-free measures sit beside it: the geometric mean of each category’s MAE ratio to A (the “typical category” improvement, all categories weighted equally), the share of categories better than A, and results grouped by category size and by origin. Uncertainty uses a 90% two-way bootstrap, redrawing categories and origins 2,000 times, seed 42; two-way because the error varies with both.

### 1.4 Experimental design

The evaluation designed seven experiments. Each answers one question and changes one switch; Table 1 lists their research questions, comparison methods and result tables.

**Table 1. Design of E1–E7**

| Experiment | Research Questions | Comparison Methods | Result Tables |
|---|---|---|---|
| E1 | Is machine learning better than baselines A and B | Each entry is compared with the two baselines on the same grid, and each entry keeps its own configuration | e1_model_comparison |
| E2 | Do page views and cart adds bring gains | Purchase features only vs adding page views, cart adds and behaviour ratios | e2_behavior_ablation |
| E3 | Does category identity help | Without category vs with category one-hot (effective for the 299 seen categories only) | e3_category_ablation |
| E4 | Which window is better, 7, 14 or 28 days | The three windows are evaluated on a common sample; not a strict single-factor experiment, because different windows also have different available features | e4_lookback_comparison |
| E5 | Which categories have the largest errors | MAE by category, improvement over A and share of error, grouped by weekly average purchases at 1, 10, 100 and 1,000 | e5_category_errors, error_by_size |
| E7 | Does the target form matter | Three targets: raw, relative and log-ratio | e7_relative_target |

E2, E3, E4 and E7 are four groups of ablation. They all use the final configuration as the base, each arm changes one switch, and the fitting method matches the selection (rolling refit origin by origin). The base arm therefore reproduces the final model of E1 exactly (validation 102.65, test 306.87), so E1, E5 and E2–E7 describe one model.

Explanation uses three methods: permutation importance of three models (800 rows, seed 42, one run); decision tree rules, where the leaf value is a multiple of last week; and an equal-width prediction interval from validation residuals, checked by leaving one origin out during validation and only coverage-checked on test. The object is always the base model without shrinkage, trained to 2019-11-30, and it reports effect size, not a causal reading.

## 2. Results, Ablation & Discussion

### 2.1 Baseline and model comparison

Is machine learning more valuable than copying last week’s purchases. Table 2 gives the MAE of all 13 entries in both stages, and the improvement over A.

**Table 2. MAE of all E1 entries in both stages and the gain over baseline A.**

| Entry | Config name | Validation MAE | vs. A | Test MAE | vs. A |
|---|---|---|---|---|---|
| Baseline A (last week) | baseline_A_L7 | 108.58 | — | 322.98 | — |
| Baseline B (14-day mean) | baseline_B_L14 | 148.67 | −36.9% | 299.42 | +7.3% |
| Baseline B (28-day mean) | baseline_B_L28 | 172.14 | −58.5% | 243.36 | +24.7% |
| KNN | knn_raw_L7_input | 160.53 | −47.9% | 206.53 | +36.1% |
| Decision tree | tree_relative_L28_input | 120.17 | −10.7% | 310.51 | +3.9% |
| Random forest | rf_relative_L7_input | 153.45 | −41.3% | 261.82 | +18.9% |
| Linear regression | linear_logratio_L14_input | 138.68 | −27.7% | 251.76 | +22.1% |
| SVR | svr_logratio_L28_input | 123.87 | −14.1% | 257.14 | +20.4% |
| AdaBoost | ada_logratio_L28_input | 114.43 | −5.4% | 250.56 | +22.4% |
| XGBoost | xgb_delta_L14_input | 114.78 | −5.7% | 310.20 | +4.0% |
| LightGBM | lgbm_raw_L14_input | 145.85 | −34.3% | 274.09 | +15.1% |
| CatBoost | cat_logratio_L14_input | 119.98 | −10.5% | 236.29 | +26.8% |
| Final model | final_linear_logratio_L14_input_w0.2 | 102.65 | +5.5% | 306.87 | +5.0% |

**Gain over A = 1 − MAE / MAE_A; positive means better than A. Validation has 2,989 item-weeks and test 1,708, all weighted equally. Configuration names match the files in reports/predictions/, so every number is traceable.**

In validation the conclusion is clear: only the final model beats baseline A; the other 11 entries and both baseline B entries are worse, and the closest, AdaBoost, is still 5.4% worse. Without shrinkage, under direct regression, none of the nine general models beats “copy last week” — which is why the final model uses a shrinkage form. It is not a preference for simple models; the complex models did not win on this data.

In test the result almost flips. The final model is still 5.0% better than A, but 9 entries score lower: KNN is best at 206.53 (36.1% better), then CatBoost at 236.29 and the 28-day mean at 243.36, down to the 14-day mean at 299.42; only XGBoost and the decision tree are worse. KNN is the worst in validation (−47.9%) and the best in test (+36.1%).

Two reasons. Test has only four weeks, and the week of 2020-02-08 runs far above the other three (A’s MAE 617.81 against 32.48–378.11), so pooled MAE is dominated by that one week; KNN is 569.12 there, only 47 above the final model, and the gap in the other three weeks cannot be earned back. Second, selection was done on validation, and changing the model because of the test ranking would turn the test set into a fit.

![Figure 1](M6_figures/figure1.png)

*Figure 1. Validation MAE by entry: only the final model (102.65) beats baseline A (108.58).*

![Figure 2](M6_figures/figure2.png)

*Figure 2. Weekly MAE ratio to baseline A: methods trade places across weeks; none wins in every week.*

Week by week, who wins depends on the demand pattern: when demand is flat the shrunk model and the baseline almost overlap; when demand jumps the unshrunk model wins big or loses big, while the shrunk one stays close. Shrinkage does not aim to win a given week; it limits the loss in the worst case. For “not giving absurd replenishment advice” that is the right trade-off; for “catching every demand spike” it is not, and that judgment belongs to the user.

### 2.2 Ablation

E2, E3, E4 and E7 all take the final configuration as reference and change one switch, so the roles of behaviour features, category identity, window length and target form can be read separately. Table 3 reports MAE differences from the reference arm; a negative number means the error goes down.

**Table 3. Change in error across the four controlled experiments**

| Experiment | Control arm→Experiment arm | ΔMAE | Test ΔMAE | Share of categories improved (validation / test) |
|---|---|---|---|---|
| E2 Behaviour features | Purchase only → Add views, cart additions and behaviour ratios | −3.32(−3.1%) | −10.92(−3.4%) | 74.9% / 82.4% |
| E3 Category identity | Not included → Add category one-hot | −0.47(−0.5%) | −19.39(−6.3%) | 67.4% / 81.7% |
| E4 History window | L7 → L14 | −4.10(−3.8%) | −1.83(−0.6%) | — |
|  | L7 → L28 | −4.67(−4.4%) | −2.65(−0.9%) | — |
| E7 Target scale | raw → log-ratio | −179.90(−63.7%) | −132.73(−30.2%) | 91.3% / 81.0% |

**E4 arms are scored on the same 2,989 validation and 1,708 test cells and differ only in lookback length and the history it makes available; the last column reports the share favoured, which for E7 is log-ratio over raw.**

E2 Behaviour features: adding views, cart additions and behaviour ratios lowers validation MAE from 105.98 to 102.65 (−3.1%) and test MAE from 317.79 to 306.87 (−3.4%), improving 74.9% and 82.4% of categories. With purchase features only the pooled gain over A is 2.4% and 1.6%; with them it is 5.5% and 5.0%. Direction and size agree across the two stages. The effect is limited: without views and cart adds the model still reaches 105.98, below A’s 108.58, so purchase records alone are usable, just slightly worse.

E3 Category identity: validation MAE moves from 102.65 to 102.18 (−0.5%) while the “typical category” gain falls from 2.9% to 2.7%; test MAE falls from 306.87 to 287.48 (−6.3%), with 81.7% of categories improving. Direction agrees, size does not. Three boundaries: the one-hot only works on the 299 seen categories, and the 128 held-out ones have no identity to learn; the arm is linear only; the test numbers come from four origins, and one shift in the cross-category mix can produce a difference this size. The final model leaves the one-hot out, because at deployment this encoding has no definition for new categories.

E4 History window: L7 is 3.8%–4.4% higher than L14 and L28 in validation, and within 1% in test. L14 and L28 give 102.65 and 102.08 in validation, 306.87 and 306.05 in test, gaps under 1% in both stages. The 14-day window comes from M5’s rolling cross-validation, chosen by pooled MAE among “model × shrinkage weight” candidates, not from E4; the 28-day window asks merchants for 14 more days of history for under 1% gain. E4 is not a strict single-factor test: changing the window also changes the available features, so its conclusion is about “the window and the history it makes available, as a whole”.

E7 Target scale: raw counts give 282.55 in validation, 160% worse than A, and 439.60 in test, 36% worse; relative-to-last-week brings the error to 110.37 and 322.44; log-ratio to 102.65 and 306.87, beating raw on 91.3% and 81.0% of categories. Weekly category purchases run from under 1 to about 100,000, and on the absolute scale one linear model cannot fit both ends; with “change relative to last week” as the target the fitted object is a dimensionless ratio and the size difference disappears. This is the largest change of the four experiments (test ΔMAE −132.73), larger than any feature switch.

### 2.3 Errors by category

Overall measures are dominated by a few large categories, so the error is split by category, category size and prediction origin. This section only describes the distribution and gives no causal explanation: the data hold no promotion calendar, inventory or stock-out records, so no hypothesis about a hard week can be verified.

The error concentrates in a few categories: in validation the 1, 5 and 10 largest-error categories hold 32.8%, 48.4% and 57.4% of total absolute error, in test 51.2%, 66.0% and 73.0%. First place is always the same smartphone category (category_id 2053013555631882655), with weekly purchases of about 109,471 in validation and 143,160 in test; the model’s MAE on it is 14,361 (A 16,316, gain 12.0%) and 67,148 (A 69,561, gain 3.5%). Without it the pooled gain on seen categories falls from 6.0% to 1.9% in validation and rises from 4.9% to 6.5% in test, so the validation gain comes mainly from this one category while the test gain does not depend on it.

![Figure 3](M6_figures/figure3.png)

*Figure 3. Validation-period error by category: the top six categories hold 50.5% of total absolute error; MAE scales roughly with mean weekly purchases.*

The error changes with size. Items split into five groups by weekly average purchases, cut at 1, 10, 100 and 1,000. Apart from the smallest group (fewer than 1 purchase a week: 1 item in validation, 3 in test), every group is slightly better than A: +3.4%, +3.0%, +2.5% and +6.7% in validation; +5.7%, +5.5%, +6.6% and +4.7% in test. The share of items better than A rises from 83.0% to 100%.

Small items have small absolute error but large relative error: validation WAPE falls from 0.618 in the 1–10 group to 0.346, 0.259 and 0.167 in the larger groups. A percentage-based warning would flag almost every small item, whose absolute effect is small; prompts should be ranked by absolute error or by share.

The error also changes with the start week, by more than an order of magnitude: in validation the final model runs from 24.8 to 349.5 (median 44.5) and A from 33.1 to 355.8 (median 50.7); in test, 43.0–616.2 (median 284.2) and 32.5–617.8 (median 320.8). In the two worst weeks (2019-12-14, A 355.8; 2020-02-08, A 617.8) it barely improves: +1.8% and +0.3%. Both sit far above normal demand, so any “copy last week” rule fails, shrinkage included. The model is close to copying last week when demand is stable, and equally helpless when demand jumps; its value sits in between.

The weekday dimension carries no information: every start is a Saturday and every target begins on a Sunday, so the table grouped by weekday has one row. This follows from the split design and is not reported as a finding; within-week patterns belong to the EDA chapter.

### 2.4 Feature importance

Permutation importance is used for all three models, since KNN has no built-in importance. Last 7-day total purchases ranks first in all three. Shuffling it raises MAE by 5.02× for KNN, 4.85× for the decision tree and 6.29× for the random forest. Every other feature is at least an order of magnitude smaller.

The second tier depends on the model. For KNN it is the 7-day mean (0.288×), promo days in the input window (0.270×) and 14-day total purchases (0.240×). For the decision tree it is the 7-day mean (0.0585×) and the week-over-week change (0.0439×). For the random forest it is last 7-day page views (0.527×) and page views in the previous 7 days (0.131×).

Browsing and cart features reach the top ranks only in the random forest. This matches E2: behavior features do carry information about the prediction, but most of it still sits in last week's purchase volume.

![Figure 4](M6_figures/figure4.png)

*Figure 4. Permutation importance: last 7-day total purchases far exceeds every other feature in all three models, and the gap is at least an order of magnitude.*

Three limits apply when reading these numbers:

1. 7-day total purchases is the base of the relative target. Shuffling it also breaks the forecast start, so the number carries both information and an anchor effect; it does not mean the feature is the most useful.

2. Some features share one source: 7-day mean = 7-day total ÷ 7, trend = week-over-week change − 1. Importance splits among correlated columns arbitrarily, so the order is unstable.

3. Importance comes from the baseline setup (no shrinkage), one model per family, 800 rows, one repeat. It explains, and is not the final model's coefficients.

A tree rule reads “prediction + 1 = (last week + 1) × multiplier”. The tree covers 9,867 training windows, 31 leaves, depth 5, 19 features. The largest leaf covers 48.3% with multiplier 0.89 (trend ≤ 1.164, two-week ratio > 0.797), the next 19.8% at 1.10; where trend > 1.164 and prior-week cart adds are larger, the multiplier falls to 0.37 (5.9%, more promo days) and 0.26 (4.9%, week-over-week > 3.2). Items that just spiked are pushed down, stable items stay near last week. The rules describe this baseline tree only, not causes, and not the final model.

### 2.5 Prediction intervals

The prediction interval is optional, and this project keeps the simplest form. Quantiles of the validation residuals give one absolute band width for every item. Validation checks coverage by leaving one origin out. Test reuses the validation band and only checks coverage.

**Table 4. Band width and measured coverage of the prediction interval**

| Nominal level | Band width (±) | Validation coverage (mean / worst origin) | Test coverage (overall / range across origins) |
|---|---|---|---|
| 50% | 10.86 | 50.7% / 23.9% | 37.9% / 27.4%–53.9% |
| 80% | 51.85 | 79.6% / 49.2% | 68.2% / 56.0%–86.7% |
| 90% | 120.92 | 89.3% / 64.9% | 82.3% / 70.7%–95.8% |
| 95% | 253.57 | 94.1% / 76.8% | 90.9% / 82.2%–98.4% |

**Band width comes from the quantiles of the validation residuals and is not recalibrated on test. Source: reports/tables/prediction_interval.csv and reports/tables/prediction_interval_test_coverage.csv.**

Mean coverage in validation sits close to nominal, so the leave-one-origin calibration works. In test every level falls short: the 90% interval covers 82.3%, the worst origin 70.7%. The band comes from validation residuals, but test error is about three times larger (A’s MAE 108.58 → 322.98), so a fixed band must be too narrow in a new period. One width covers every item, so the interval only gives a sense of the overall error scale and should not appear on the site as a calibrated confidence level.

### 2.6 Limitations

1. The test set is not an independent check. The setup changed several times after the test scores were taken, so the final test numbers are a reference only; the validation numbers carry the main weight.

2. The gain is small, and the validation and test rankings nearly flip. Test has only 4 origins, and the error differs widely across them. The data covers five months, and each seasonal event appears once, so the model cannot learn how one event differs from the next.

3. One item dominates the pooled metric. The smartphone item holds 32.8% of validation error and 51.2% of test error, so the selection rule (pooled MAE or typical item) changes the final setup. The E6 sensitivity results already show this.

4. The linear design matrix is collinear. In the 14-day window cal_target_holiday is 0 in every window (the five-month run passed no holidays), the trend equals the week-over-week change minus 1, and the purchase-count features move together. The model has no regularization, so the coefficients are not unique and do not read as effect sizes. The prediction is still unique.

5. The deployed model is not the model that was scored. model_card records a refit on all 34,983 windows before 2020-02-29, including the validation and test weeks. The validation and test scores describe the fit before each origin, and the error of the deployed model was never measured. Replaying these dates on the site returns in-sample results. The two cannot be merged into one number.

6. The promo flag is sensitive. An early version built the flag from a forward-looking window. For the same arm, validation MAE came out at 122.41, 412.41 and 1,230.99 under three builds: centered window, previous 15 days only, and no flag. The current flag uses the previous 15 days only, and the event set that carries target-week information is no longer used in any reported result. The conclusions still lean heavily on how the flag is built.

7. The E3 and E4 results have a range. E3 tested one family, the linear model. The three E4 windows do not offer the same features, so E4 is not a clean one-factor test. Both hold under this experimental setup only.

8. The prediction interval is not a calibrated confidence interval. One band width covers every item, test coverage sits below the nominal level, so the band only gives a sense of the overall error scale.

## 3. Appendix: Individual contribution

**Role:** Evaluation-layer code, experiments E1–E7, error analysis, model interpretation and the report.

**Tasks:**

1. Built the evaluation layer: metrics.py (MAE/RMSE/WAPE, gain over the baseline, aggregation by item and by origin, bootstrap) and ablation.py (on/off arms for E2/E3/E4/E7, prediction intervals).

2. Designed and ran E1–E7. Tuning for E6 belongs to M5.

3. Produced all result tables, four result figures and metrics.json.

4. Wrote the Experimental Setup and Evaluation part of the report, plus the Results, Ablation and Discussion chapter.

**Problems and fixes:**

1. Target leak: the `all` event set counted target-week events as input. Removed it and reran the whole chain.

2. Month feature equals the time index: each month appears once in five months, and the unregularized linear model pushed it out to the test weeks. Deleted it; validation MAE went from 88.31 back to 102.65, so most of the earlier gain came from this feature.

3. Promo flag looked ahead: switched to “previous 15 days only”. For the same arm, validation MAE moved from 122.41 to 412.41, and the sensitivity went into the limitations.

4. Ablation and selection used different protocols: the ablation arms were fitted once. Changed to a rolling refit before each origin, and the baseline arm then reproduces 102.65 / 306.87 exactly.

5. No clipping before shrinkage: negative inner predictions were mixed in directly. Predictions are clipped to 0 first, then shrunk.

6. Correlated evaluation units: a sliding window made neighbouring evaluations share 6 target days. Fixed a 7-day step with no overlap.

7. Anomalous day: on 2020-01-02 purchases were 0 for every item while page views looked normal. Dropped the whole window instead of filling zeros. WAPE is left blank when the denominator is 0; MAPE is not used.

8. Test coverage of the prediction interval ran low (82.3% at the 90% level). Reported as is, not covered up by the validation numbers.

**Reproduction and artifacts:**

Running: Evaluation entry: `python scripts/run_experiments.py --split test`, with `--split val` for validation. E1 and E5 only read the prediction files written by M5 and do not retrain.

Artifacts:

1. Metric summary: models/metrics.json

2. Result tables: reports/tables/ (validation) and reports/tables/test/ (test); file names match the fourth column of Table 1

3. Console logs: reports/experiment_logs/m6/, holding the command, run time and warnings of each run

4. Figures: reports/figures/, built by scripts/export_figures.py from reports/tables/, so these are validation figures

5. Interval check: reports/tables/prediction_interval.csv (band width and validation coverage) and prediction_interval_test_coverage.csv (test coverage)

Randomness:

- Seed 42 across the pipeline. Permutation importance uses a fixed 800-row sample and one repeat. Bootstrap runs 2,000 times, resampling both sides, at the 90% level.
