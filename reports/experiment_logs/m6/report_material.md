# M6 report material — Experimental Setup & Evaluation, Results, Ablation & Discussion

Draft for the group report (six pages) plus the content of slide 7.
Numbers below come from the runs of 6 December 2026 after the month feature was removed: the
model selection without the `events=all` set, and the ablation arms refit like the model selection. Validation tables are in
`reports/tables/`, test tables in `reports/tables/test/` and `models/metrics.json` (1,708 cells). The validation figures are kept
beside the test figures because the model choice, the ablation order and the interval
calibration are validation results. Both sets are reproducible from this repository.

---

## 1. Experimental Setup & Evaluation

### 1.1 Data and aggregation

The experiments use the REES46 multi-category store log, aggregated to one row per
(category, day) over 2019-10-01 to 2020-02-29: 96,408 daily rows for 690 categories, and
1,607,329 purchase events over the scored validation cells.

The store reassigned category identifiers in December 2019, so an identifier is not a stable
product group across the whole period. We therefore attach every purchase event to the
category its product belonged to in October-November (product-home attribution) and aggregate
on that map. All reported numbers come from this product-home aggregation, not from the
candidate tables used for category selection.

427 of 690 categories qualify for modelling; 299 are *seen* (their history is used in fitting)
and 128 are *held out* (scored, never fitted). Held-out categories test whether the model
transfers to categories it has never seen, which is the realistic case for a shop that keeps
adding product groups.

### 1.2 Evaluation grid

The unit of evaluation is one category over one seven-day window. An origin *t* is the last
input day; the target is t+1 … t+7. Every category appears on every origin of its split, so the
grid is balanced and each cell carries equal weight.

| Split | Origins (last input day) | Categories | Cells |
|---|---|---:|---:|
| Validation | 11-30, 12-07, 12-14, 12-21, 01-04, 01-11, 01-18 | 427 | 2,989 |
| Test | 02-01, 02-08, 02-15, 02-22 | 427 | 1,708 |

The 2019-12-28 origin is dropped because its target window covers 2020-01-02, a date with zero
purchases in every category while views stay normal — treated as a tracking outage rather than
a true zero. Validation targets end strictly before the first test origin; test targets do not
overlap.

### 1.3 Baselines

Two forecast-free baselines are scored by the same function as every model:

- **Baseline A** — last week's seven-day purchase total (the seasonal-naïve reference).
- **Baseline B** — the mean weekly purchase level over the input window (two weeks at lookback
  14, four at 28). At lookback 7 it equals baseline A by construction.

### 1.4 Metrics

- **MAE** over pooled cells; **RMSE** alongside it because it reacts to the heavy tail;
  **WAPE** = Σ|error| / Σactual, scale-free.
- **improvement_vs_A** = 1 − MAE / MAE_A. The same definition uses baseline B.
- **Per category**: MAE averaged over origins, and **error_share** = that category's absolute
  error divided by the total.
- **Distribution-aware companions**: `share_cats_beating_A` and `median_cat_improve_vs_A`,
  reported because pooled MAE can improve while most categories do not.
- **Typical-category improvement** = 1 − AvgRelMAE: each category's MAE divided by baseline A's
  MAE on the same cells, averaged geometrically over categories (Davydenko & Fildes, 2013).
  Every category counts the same whatever its size, whereas in the pooled MAE smartphones alone
  carry a third to a half of the error. It is reported next to the pooled score; the model is
  selected on the pooled score (§2.6 shows what changes otherwise).
- **Uncertainty**: 90% two-way bootstrap intervals (2,000 draws) that resample categories and
  origins independently (`reports/tables/product_home/selection_bootstrap.csv`).
- **Per origin**: the improvement over baseline A in every scored week
  (`reports/tables/stability_by_origin.csv`), because a pooled number can hide one very bad
  week.

Forecasts are clipped at zero before scoring, so no reported forecast is negative.

### 1.5 Models and the final configuration

Nine model families were compared on the same features (17 behaviour and calendar columns plus
two input-window promotion counts): k-nearest neighbours, decision tree, random forest, linear
regression, SVR, AdaBoost, XGBoost, LightGBM and CatBoost, each with four target types
(raw, relative, delta, log-ratio) and lookbacks of 7, 14 and 28 days, followed by tuning of six
families. Model selection uses rolling origins: at every validation origin each model is refit
on the seen-category windows whose target ends before that origin.

Only promotion information known at the forecast origin is used. Promotion days are detected
from site-wide traffic against the median of the previous 15 days, and only the promotion days
inside the input window enter the model. The `all` event set, which adds the number of promotion
days inside the target week, is no longer part of tuning or model selection: a forecaster cannot
know that count from the data, so a configuration using it is not a fair candidate.

The month of the target week is not a feature. An earlier version used it as a number; with five
months of data each month occurs once, so the linear model read it as a time index and
extrapolated it, and it produced most of the gain reported then (§3.2).

The final configuration is a **shrink-to-last-week** forecast on top of a linear regression with
a log-ratio target:

> ŷ = last_week + 0.2 × (linear log-ratio fit − last_week)

where the log-ratio fit predicts log((next week + 1) / (last week + 1)) from a 14-day lookback.
The pair (model, w) with the lowest rolling-origin validation MAE on seen categories was chosen.

### 1.6 Protocol discipline

Model family, target transform, lookback and shrink weight are decided on the validation grid
only. The test grid is scored by one run of `scripts/run_experiments.py --split test`, which
writes `models/metrics.json`. The test split was scored several times on 5 and 6 December, each
time after a change to the protocol: causal promotion labels, the rolling refit of the
ablations, the typical-category score of §2.6 (tried and withdrawn), and the removal of the month
feature. Each of these changes was motivated by the validation weeks or by a review of the code,
but they were made after test numbers had been seen, so the test score is not fully independent
of the model choice.

---

## 2. Results

### 2.1 Model comparison (E1, validation)

| Entry | MAE | RMSE | WAPE | vs A |
|---|---:|---:|---:|---:|
| **Final (linear log-ratio, L14, w = 0.2)** | **102.65** | **1,256.89** | **0.191** | **+5.46%** |
| Baseline A (last week) | 108.58 | 1,276.52 | 0.202 | — |
| AdaBoost (log-ratio, L28) | 114.43 | 1,335.77 | 0.213 | −5.39% |
| XGBoost (delta, L14) | 114.78 | 1,279.82 | 0.213 | −5.71% |
| CatBoost (log-ratio, L14) | 119.98 | 1,348.57 | 0.223 | −10.50% |
| Decision tree (relative, L28) | 120.17 | 1,293.31 | 0.224 | −10.68% |
| SVR (log-ratio, L28) | 123.87 | 1,343.78 | 0.230 | −14.09% |
| Linear (log-ratio, L14, unshrunk) | 138.68 | 1,434.33 | 0.258 | −27.73% |
| LightGBM (raw, L14) | 145.85 | 1,772.18 | 0.271 | −34.32% |
| Random forest (relative, L7) | 153.45 | 1,558.42 | 0.285 | −41.33% |
| k-NN (raw, L7) | 160.53 | 1,421.35 | 0.299 | −47.85% |
| Baseline B (L14 / L28) | 148.67 / 172.14 | | 0.277 / 0.320 | — |

On the validation weeks only the shrunk configuration beats baseline A on the pooled MAE: no
unshrunk model does. For the typical category the final model gains +2.9%, and every unshrunk
model is behind baseline A (AdaBoost −3.4%, unshrunk linear −3.9%, CatBoost −5.9%).
The gain is broad in count (70.0% of categories beat baseline A, median per-category gain
+3.4%) but small, and its size is concentrated: smartphones alone carry 32.8% of the final
model's error, and the drop of smartphone MAE from 16,316 to 14,361 accounts for about three
quarters of the pooled gain. Across the seven validation weeks the gain ranges from −7.5% to
+34.6% (§2.3).

**Test split (1,708 cells).** MAE 306.87 against baseline A 322.98 (**+4.99%**), RMSE 4,055.55
vs 4,199.82, WAPE 0.459 vs 0.483; 89.5% of categories beat baseline A, median per-category
gain +6.2%; typical category +5.6%. Seen +4.86%, held out +6.72%.

**The final model is not the best entry on the test grid.** Nine entries score below it:
k-NN 206.53, CatBoost 236.29, baseline B (L28) 243.36, AdaBoost 250.56, the unshrunk linear
model 251.76, SVR 257.14, random forest 261.82, LightGBM 274.09 and baseline B (L14) 299.42.
February is a promotion-heavy month in which smoothing over several weeks pays, while the
validation weeks reward staying close to last week. The configuration was fixed on validation
and is reported as it stands; all thirteen entries are listed in `models/metrics.json` under
`e1_all_entries`.

### 2.2 Seen versus held-out categories

| Split | Group | Cells | Baseline A | Final | vs A | Categories beating A |
|---|---|---:|---:|---:|---:|---:|
| Validation | Seen (299) | 2,093 | 134.37 | 126.34 | +5.97% | 69.6% |
| Validation | Held out (128) | 896 | 48.33 | 47.31 | +2.11% | 71.1% |
| Test | Seen (299) | 1,196 | 428.80 | 407.98 | +4.86% | 90.6% |
| Test | Held out (128) | 512 | 75.79 | 70.70 | +6.72% | 86.7% |

The 90% bootstrap intervals of the pooled gain are −1.4% to +21.0% (seen) and −0.9% to +6.6%
(held out) on validation, and −0.4% to +12.5% and −0.7% to +14.1% on test; all four include
zero. The typical-category gain is +2.9% / +3.0% (seen / held out) on validation and
+5.7% / +5.1% on test.

### 2.3 Stability across weeks and periods

| Split | Origin | Final vs A |
|---|---|---:|
| Validation | 2019-11-30 | +12.3% |
| Validation | 2019-12-07 | −4.9% |
| Validation | 2019-12-14 | +1.8% |
| Validation | 2019-12-21 | +22.9% |
| Validation | 2020-01-04 | −7.5% |
| Validation | 2020-01-11 | +34.6% |
| Validation | 2020-01-18 | +25.1% |
| Test | 2020-02-01 | **−32.3%** |
| Test | 2020-02-08 | +0.3% |
| Test | 2020-02-15 | +10.0% |
| Test | 2020-02-22 | +13.5% |

The weekly gain varies widely. In the test week starting 2 February the model is **32% worse
than last week** (MAE 42.98 against 32.48); it is the lowest-volume test week, and the loss
comes from seen categories (−41.8%) while held-out ones are level. The two weeks with the
largest volume in validation (origins 14 December and 4 January) are +1.8% and −7.5%, so the
pooled gain comes mostly from quieter weeks. On the original, unmodified October-November data
(test weeks 17-30 November, `reports/tables/product_home/two_month_check/test_summary.csv`) the
same configuration is 5.4% better than last week on seen categories and 5.8% on held-out ones,
beating it on 91.5% and 87.9% of the categories, with −11.5% and +15.4% in the two weeks.

The final model stays close to last week by construction (w = 0.2), so its losses are smaller
than those of the earlier configuration with the month feature (−88.9% in its worst week), but
so are its gains.

### 2.4 Prediction intervals

Residual quantiles of the final model, built leave-one-origin-out on validation; on test the
band comes from all validation residuals and coverage is measured on the test cells
(`reports/tables/test/prediction_interval_test_coverage.csv`).

| Nominal level | Band | Validation coverage (worst origin) | Test coverage (worst origin) | Mean width (validation) |
|---|---:|---:|---:|---:|
| 50% | 10.86 | 0.507 (0.239) | 0.379 (0.274) | 20.61 |
| 80% | 51.85 | 0.796 (0.492) | 0.682 (0.560) | 86.25 |
| 90% | 120.92 | 0.893 (0.649) | 0.823 (0.707) | 183.13 |
| 95% | 253.57 | 0.941 (0.768) | 0.909 (0.822) | 348.65 |

Coverage is close to nominal on validation as a whole but far below it in the worst week, and
it falls short on test. A single band does not describe all weeks.

### 2.5 Where the error sits (E5)

On validation the five worst categories carry 48.4% of the final model's absolute error, the
ten worst 57.4%, and smartphones alone 32.8%. On test smartphones carry 51.2% and the final
model is 3.5% better than last week there.

| Size band (mean weekly purchases) | Categories (val) | Val vs A | Categories (test) | Test vs A |
|---|---:|---:|---:|---:|
| < 1 | 1 | −3.0% | 3 | −13.8% |
| 1–10 | 60 | +3.4% | 47 | +5.7% |
| 10–100 | 194 | +3.0% | 199 | +5.5% |
| 100–1k | 150 | +2.5% | 149 | +6.6% |
| ≥ 1k | 22 | +6.7% | 29 | +4.7% |

The bands below 1 hold one and three categories with almost no purchases and are not
interpreted. The gain is small in every size band. The weekday table collapses to a single row
(Sunday): every origin is a Saturday, so a weekday breakdown is structurally impossible on this
grid.

### 2.6 Sensitivity to the selection score

Selecting every configuration, shrink weight and the final model on the typical-category score
instead of the pooled MAE keeps the model (linear regression, log-ratio target, 14-day lookback)
but raises the weight to w = 0.4. It scores 105.15 on validation (+3.2% pooled, typical +3.8%)
and 291.97 on test (+9.6%, typical +10.6%); its worst weeks are −15.2% (validation) and −74.5%
(test), and on the two-month check it gains +11.6% / +9.6% for the typical seen / held-out
category. The larger weight gains more on test and loses more in the worst weeks. This score was
tried after the test weeks had been scored, so it is reported as a sensitivity analysis and not as
the final model (`reports/tables/product_home/sensitivity_avg_rel/`).

---

## 3. Ablation & Discussion

Each arm changes exactly one switch on the final configuration (product-home source, 427
categories, linear model, log-ratio target, w = 0.2, input-window promotion counts, behavioural
features on, category identity off, lookback 14, seed 42). Every arm is fitted the way the model
selection was: a new fit before each validation origin on the windows whose target ends before
it, and one fit before 1 February for the four test weeks. The base arm is therefore the final
model itself (validation 102.65, test 306.87).

| Experiment | Question | Reference | Arm(s) | Δ MAE (val) | Δ MAE (test) | Typical category, val / test |
|---|---|---:|---:|---:|---:|---:|
| E2 | Does behavioural history help? | purchases only 105.98 | + views and cart 102.65 | −3.32 | −10.92 | +1.5% → +2.9% / +2.9% → +5.6% |
| E3 | Does category identity help? | without 102.65 | with 102.18 | −0.47 | −19.39 | +2.9% → +2.7% / +5.6% → +8.1% |
| E4 | Which lookback is adequate? | L7 106.75 | L14 102.65 / L28 102.08 | −4.10 / −4.67 | −1.83 / −2.65 | L7 +1.9%, L14 +2.9%, L28 +2.9% / +4.2%, +5.6%, +5.6% |
| E7 | Does the target transform matter? | raw 282.55 | relative 110.37 / log-ratio 102.65 | −172.19 / −179.90 | −117.16 / −132.73 | relative +1.8%, log-ratio +2.9% / +5.0%, +5.6% |

The ablations run on all 427 categories, while the selection used the seen ones, so an arm can
score slightly better than the base here (E3, E4 at lookback 28) without contradicting the
selection.

**E7: the target transform is the largest switch.** A raw-count linear model is unusable (MAE
282.55 on validation, 439.60 on test). Both relative-scale targets fix it and make 81-91% of
categories better than the raw arm. The log-ratio target is ahead of the relative one in both
periods and on both scores.

**E2: behavioural history helps in both periods.** Adding views and add-to-cart events to
purchase history lowers MAE by 3.32 on validation and 10.92 on test, and helps 75% / 82% of
categories.

**E3: category identity barely matters on validation and helps on test.** 299 identity columns
lower the validation MAE by 0.47 and the test MAE by 19.39; they help 67% / 82% of categories.
It is not used in the final model because held-out categories carry none.

**E4: 14 and 28 days are close; 7 days is worse.** Lookbacks 14 and 28 are within 0.6 MAE of
each other on validation and within 0.9 on test, and both beat lookback 7 in both periods.

### 3.1 Interpretation

Permutation importance on a fixed 800-row validation sample (seed 42, unshrunk log-ratio-target
models at lookback 14, fitted once) ranks `purchase_last7_total` first by a wide margin: shuffling it multiplies MAE by 6.0×
(k-NN), 5.8× (tree) and 7.3× (random forest). The next contributors add at most 53%
(`views_last7_total` in the random forest).

The decision tree (fitted on the 9,867 training windows with a log-ratio target, 31 leaves,
depth 5) is readable in count units. The largest leaf, 48.3% of the windows with few promotion
days in the input weeks and no sharp rise in the last week, multiplies last week by 0.89; the
leaves after a sharp rise multiply it by 0.26 to 0.79, and the leaves with more than four
promotion days in the last input week by 0.51 to 2.42. The tree describes the shape of what was learned on
October-November, not why purchases moved.

The linear model's coefficients are not identified: at lookback 14 `cal_target_holiday` is
constant and `purchase_trend` equals `purchase_wow_ratio` − 1. Predictions and every metric are
unaffected; coefficient-level readings are not effect sizes.

### 3.2 Limitations

1. **The gain is small and unstable.** +5.5% on validation and +5.0% on test, with 90%
   intervals that include zero, −32.3% in the test week from 2 February, and a weekly range
   of −7.5% to +34.6% on validation.
2. **The model chosen on validation is not the best on test.** Nine entries, including the
   28-day weekly average (+25.5% on seen categories), score below it in February, while the
   same average is 60.6% worse than last week on validation.
3. **The month feature inflated earlier results.** Until 6 December (change log entry 5 in `docs/evaluation_protocol.md`) the
   features included the month of the target week as a number. With each month occurring once,
   the linear model extrapolated it as a time index; it produced most of the earlier reported
   gain (+20.5% on validation, seen categories), and without it that configuration is 15.8%
   worse than last week.
4. **Test weeks were looked at.** The idea of shrinking towards last week came partly from
   inspecting test weeks, the test split was rescored several times, the typical-category score
   of §2.6 was tried after the test weeks had been scored, and the month feature was removed
   after that. The test score is not fully independent of the model choice.
5. **The evaluated model is not the deployed model.** `models/model_card.json` records a refit
   on all five months (34,983 windows, targets up to 2020-02-29). The validation and test
   numbers describe the rolling and pre-February fits; the deployed artefact's own error is not
   measured.
6. **The grid is weekly and Saturday-anchored**, so nothing here speaks to within-week accuracy.

### 3.3 Conclusion

Last week's purchases are hard to beat seven days ahead. On this data no model beats "same as
last week" by a large and steady margin. A linear log-ratio model shrunk 20% of the way from last
week gives a small improvement on the validation weeks (+5.5%) and the test weeks (+5.0%), on most
categories, and its worst week is 32% worse than last week. The larger gain reported earlier came
from the month feature, which the model used as a time index. The practical message is to show
the forecast next to last week and the four-week average, and to treat the model as a small
correction to those references rather than a replacement.

---

## 4. Slide 7 — M6 content

Title: **Evaluation: baseline-relative, and how stable**

- Validation: **102.65 MAE vs 108.58 baseline A (+5.5%)**; 70.0% of 427 categories beat the
  baseline; seen +6.0%, held out +2.1%; 90% intervals include zero.
- Test: **306.87 MAE vs 322.98 (+5.0%)**; seen +4.9%, held out +6.7%; nine entries, led by
  k-NN, CatBoost and the 28-day average, score lower in February.
- Weekly range: −7.5% to +34.6% on validation, **−32% in the week from 2 February**;
  smartphones carry 33% (val) and 51% (test) of the error.
- Month feature removed: it acted as a time index and produced most of the earlier +20.5%.
- Ablations (refit like the selection): target transform decisive (283 → 103); behaviour helps
  in both periods; category identity helps on test only; lookback 14 or 28 beats 7.
- Sensitivity: selecting on the typical-category score keeps linear log-ratio L14 with
  w = 0.4 (val 105.15, test 291.97, worst week −75%).
- Intervals: 90% band covers 89% on validation but 65% in the worst week and 82% on test.

---

## Notes for the group (not part of the report text)

1. The text above is written in English in the report style and can be pasted into M1's
   combined draft. Validation and test numbers sit side by side; do not mix the columns.
2. Figures: §2.1 → `reports/figures/e1_model_comparison.png`; §2.5 → `e5_category_errors.png`;
   §3.1 → `feature_importance.png`. All three show validation data.
3. Keep the limitations on the small, unstable gain and the month feature (§3.2 no. 1-3); they
   answer the first questions a reviewer will ask.
4. Numbers in earlier versions of this file belong to superseded runs and must not be quoted:
   everything computed with the month feature, in particular linear relative L7, w = 0.4
   (88.31 / +18.67%, 298.73 / +7.51%) and linear log-ratio L14, w = 0.4 (91.41, 265.76); the
   single-fit ablations (base arm 236.76 on validation); and linear log-ratio w = 0.1
   (104.96 / +1.66%, 299.79 / +7.18%).
