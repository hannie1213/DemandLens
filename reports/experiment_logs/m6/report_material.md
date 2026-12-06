# M6 report material — Experimental Setup & Evaluation, Results, Ablation & Discussion

Draft for the group report (six pages) plus the content of slide 7.
Numbers below come from the run of 6 December 2026, after the model selection was repeated
without the `events=all` set: validation tables in `reports/tables/`, the single test run in
`reports/tables/test/` and `models/metrics.json` (1,708 cells). The validation figures are kept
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
- **Per origin**: the improvement over baseline A in every scored week
  (`reports/tables/stability_by_origin.csv`), because a pooled number can hide one very bad
  week.

Forecasts are clipped at zero before scoring, so no reported forecast is negative.

### 1.5 Models and the final configuration

Nine model families were compared on the same features (18 behaviour and calendar columns plus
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

The final configuration is a **shrink-to-last-week** forecast on top of a linear regression with
a relative target:

> ŷ = last_week + 0.4 × (linear relative fit − last_week)

where the relative fit predicts next week / (last week + 1) from a 7-day lookback. The pair
(model, w) with the lowest rolling-origin validation MAE on seen categories was chosen; the
selection gives the same model and weight as before the `all` set was removed, and the stored
model file is byte-for-byte unchanged.

### 1.6 Protocol discipline

Model family, target transform, lookback and shrink weight are decided on the validation grid
only. The test grid is scored by one run of `scripts/run_experiments.py --split test`, which
writes `models/metrics.json`. The earlier test run of 5 December scored a different final
configuration (linear log-ratio, w = 0.1) whose promotion labels used a centred window; the
protocol changed, so the test tables were regenerated once for the current configuration.

---

## 2. Results

### 2.1 Model comparison (E1, validation)

| Entry | MAE | RMSE | WAPE | vs A |
|---|---:|---:|---:|---:|
| Baseline A (last week) | 108.58 | 1,276.52 | 0.202 | — |
| **Final (linear relative, w = 0.4)** | **88.31** | **961.40** | **0.164** | **+18.67%** |
| CatBoost (log-ratio, L14) | 110.68 | 1,151.50 | 0.206 | −1.94% |
| AdaBoost (relative, L7) | 117.62 | 1,357.79 | 0.219 | −8.32% |
| XGBoost (log-ratio, L14) | 123.09 | 1,403.90 | 0.229 | −13.36% |
| SVR (log-ratio, L28) | 126.23 | 1,510.54 | 0.235 | −16.26% |
| Linear (relative, L7, unshrunk) | 130.08 | 1,063.09 | 0.242 | −19.80% |
| Decision tree (relative, L28) | 136.33 | 1,451.63 | 0.254 | −25.56% |
| Random forest (log-ratio, L28) | 140.33 | 1,446.56 | 0.261 | −29.25% |
| LightGBM (raw, L14) | 143.80 | 1,504.35 | 0.267 | −32.44% |
| k-NN (delta, L14) | 144.66 | 1,374.80 | 0.269 | −33.23% |
| Baseline B (L14 / L28) | 148.67 / 172.14 | | 0.277 / 0.320 | — |

On the validation weeks only the shrunk configuration beats baseline A: no unshrunk model does.
The gain is broad in count (71.7% of categories beat baseline A, median per-category gain
+7.3%) but its size is concentrated: smartphones alone carry 29.6% of the final model's error,
and the drop of smartphone MAE from 16,316 to 11,150 accounts for about 60% of the pooled gain.
The gain is also concentrated in time: one origin (4 January) improves by 71%, while the
origin of 7 December is 55% worse than last week (§2.3).

**Test split (1,708 cells).** MAE 298.73 against baseline A 322.98 (**+7.51%**), RMSE 3,890.87
vs 4,199.82, WAPE 0.447 vs 0.483; 76.6% of categories beat baseline A, median per-category
gain +15.4%. Seen +6.72%, held out +17.97%.

**The final model is not the best entry on the test grid.** Nine entries score below it:
XGBoost 241.36, baseline B (L28) 243.36, random forest 244.43, SVR 250.33, CatBoost 255.03,
LightGBM 267.10, decision tree 282.83, the unshrunk linear model 284.95 and k-NN 292.85.
Baseline B (L14) at 299.42 is level with it. February is a promotion-heavy month in which
smoothing over several weeks pays, while the validation weeks reward staying close to last week.
The configuration was fixed on validation and is reported as it stands; all thirteen entries
are listed in `models/metrics.json` under `e1_all_entries`.

### 2.2 Seen versus held-out categories

| Split | Group | Cells | Baseline A | Final | vs A | Categories beating A |
|---|---|---:|---:|---:|---:|---:|
| Validation | Seen (299) | 2,093 | 134.37 | 106.78 | +20.53% | 71.9% |
| Validation | Held out (128) | 896 | 48.33 | 45.15 | +6.60% | 71.1% |
| Test | Seen (299) | 1,196 | 428.80 | 400.00 | +6.72% | 75.9% |
| Test | Held out (128) | 512 | 75.79 | 62.17 | +17.97% | 78.1% |

The ordering of the two groups flips between the periods, which is another sign that the size
of the gain depends on the weeks scored rather than on how well the model knows a category.

### 2.3 Stability across weeks and periods

| Split | Origin | Final vs A | rf log-ratio L28, w = 0.1, vs A |
|---|---|---:|---:|
| Validation | 2019-11-30 | +16.7% | +18.9% |
| Validation | 2019-12-07 | −54.7% | +3.1% |
| Validation | 2019-12-14 | +11.3% | +0.2% |
| Validation | 2019-12-21 | +3.4% | −9.2% |
| Validation | 2020-01-04 | +71.4% | +3.3% |
| Validation | 2020-01-11 | −4.0% | −3.2% |
| Validation | 2020-01-18 | −10.5% | −5.4% |
| Test | 2020-02-01 | **−88.9%** | +11.3% |
| Test | 2020-02-08 | +8.2% | −1.7% |
| Test | 2020-02-15 | +23.3% | +9.1% |
| Test | 2020-02-22 | −4.8% | +6.6% |

The final model is unstable. In the test week starting 2 February it is **89% worse than last
week** (MAE 61.35 against 32.48), almost entirely because of smartphones, and it loses by 10%
or more in three of the eleven weeks. On the original, unmodified October-November data (test
weeks 17-30 November, `reports/tables/product_home/two_month_check/test_summary.csv`) the same
configuration is **9.9% worse than last week on seen categories** and 4.0% worse on held-out
ones, beating it on only 40% and 42% of the categories. The five-month gain does not carry over
to that period.

**A more stable reference.** The random forest with a log-ratio target, a 28-day lookback and
w = 0.1 is the steadier alternative from the same shrink search
(`reports/tables/product_home/shrink_cv.csv`, `shrink_test.csv`). Its gain is small: +1.0% seen
and −0.7% held out on validation (+0.8% pooled), +3.5% seen and +3.2% held out on test.
In exchange its worst week is −9.2% instead of −88.9%, and it beats baseline A on 92.6% of seen
and 89.1% of held-out categories in the test weeks (final: 75.9% and 78.1%). It was not
selected because the selection rule is the lowest validation MAE, and it is reported here as the
comparison a cautious user should keep in mind: the final model buys a larger average gain with
much larger week-to-week risk.

### 2.4 Prediction intervals

Residual quantiles of the final model, built leave-one-origin-out on validation; on test the
band comes from all validation residuals and coverage is measured on the test cells
(`reports/tables/test/prediction_interval_test_coverage.csv`).

| Nominal level | Band | Validation coverage (worst origin) | Test coverage (worst origin) | Mean width (validation) |
|---|---:|---:|---:|---:|
| 50% | 11.21 | 0.503 (0.253) | 0.395 (0.286) | 21.28 |
| 80% | 51.44 | 0.799 (0.501) | 0.713 (0.574) | 84.73 |
| 90% | 118.82 | 0.893 (0.632) | 0.848 (0.710) | 177.54 |
| 95% | 246.55 | 0.940 (0.759) | 0.916 (0.822) | 333.83 |

Coverage is close to nominal on validation as a whole but far below it in the worst week, and
it falls short on test. A single band does not describe all weeks.

### 2.5 Where the error sits (E5)

On validation the five worst categories carry 44.7% of the final model's absolute error, the
ten worst 53.5%, and smartphones alone 29.6%. On test smartphones carry 54.3% and the final
model is only 0.45% better than last week there.

| Size band (mean weekly purchases) | Categories (val) | Val vs A | Categories (test) | Test vs A |
|---|---:|---:|---:|---:|
| < 1 | 1 | −54.0% | 3 | −60.1% |
| 1–10 | 60 | +9.1% | 47 | +6.8% |
| 10–100 | 194 | +6.4% | 199 | +11.8% |
| 100–1k | 150 | +6.2% | 149 | +17.2% |
| ≥ 1k | 22 | +24.2% | 29 | +5.8% |

The bands below 1 hold one and three categories with almost no purchases and are not
interpreted. The weekday table collapses to a single row (Sunday): every origin is a Saturday,
so a weekday breakdown is structurally impossible on this grid.

---

## 3. Ablation & Discussion

Each arm changes exactly one switch on the final configuration (product-home source, 427
categories, linear model, relative target, w = 0.4, input-window promotion counts, behavioural
features on, category identity off, lookback 7, seed 42). Unlike the model selection, every arm
is fitted **once**, on windows whose target ends before the first validation origin
(30 November), and scored on the validation grid; the test arms use the same single fit.

| Experiment | Question | Reference | Arm | Δ MAE (val) | Δ MAE (test) |
|---|---|---:|---:|---:|---:|
| E2 | Does behavioural history help? | purchases only 235.32 | + views and cart 236.76 | +1.44 | −15.40 |
| E3 | Does category identity help? | without 236.76 | with 199.56 | −37.21 | −162.17 |
| E4 | Which lookback is adequate? | L7 236.76 | L14 119.85 / L28 197.40 | −116.91 / −39.36 | −261.45 / −91.72 |
| E7 | Does the target transform matter? | raw 536.49 | relative 236.76 | −299.72 | −169.92 |

**The single-fit harness is much worse than the rolling refit.** The same configuration scores
88.31 when it is refit at every validation origin (E1) and 236.76 when it is fitted once on
October-November (the base arm here), against 108.58 for baseline A. Every ablation arm except
L14 loses to baseline A on validation. The October-November training weeks contain the largest
promotion of the period, and a relative-target linear model fitted only there extrapolates
poorly into December-January. The ablation therefore compares arms within a weak regime: the
direction of each effect is informative, its size is not a statement about the final model.
For the same reason E1/E5 and E2–E7 must not be read as one series.

**E7: the target transform is still the largest switch.** A raw-count linear model is unusable
(MAE 536.49 on validation, WAPE 1.00); the relative target cuts the error by 56% and makes 98%
of categories better than the raw arm.

**E2: behavioural history does not help in this configuration.** Views and cart change the
validation MAE by +1.44 and help only 22.7% of categories; on test they help by 15.40 MAE. The
effect is small and changes sign between periods.

**E3: category identity helps the single-fit linear model.** With the relative target and
shrinkage, 299 identity columns lower validation MAE from 236.76 to 199.56 and help 71.7% of
categories. This reverses the earlier log-ratio result, where identity caused severe
overfitting; the identity block partly absorbs the level shift between the training and
validation periods. It is not used in the final model because held-out categories carry no
identity.

**E4: lookback 14 is best in the single-fit harness** (119.85 against 236.76 at L7 and 197.40
at L28 on validation; 310.70 against 572.15 and 480.43 on test). In the rolling refit of the
model selection the 7-day lookback won for the linear model. A longer window smooths the
promotion-driven swings that a once-fitted model cannot follow, so the lookback ranking depends
on how often the model is refit.

### 3.1 Interpretation

Permutation importance on a fixed 800-row validation sample (seed 42, unshrunk relative-target
models fitted once) ranks `purchase_last7_total` first by a wide margin: shuffling it multiplies
MAE by 5.3× (k-NN), 3.9× (tree) and 7.1× (random forest). The next contributors add at most 26%
(`purchase_cart_ratio` in the random forest).

The decision tree (fitted on the 11,960 training windows with a log-ratio target, 32 leaves,
depth 5) is readable in count units. The largest leaf, 24.1% of the windows with no promotion in
the input week, multiplies last week by 1.08; the leaves with promotion days in the input week
multiply it by 0.78 to 0.91, and one promotion leaf (9.5% of windows, higher cart/view ratio)
by 0.34. The tree describes the shape of what was learned on October-November, not why
purchases moved.

The linear model's coefficients are not identified: at lookback 7 nine of the 20 columns are
constant and two are exact functions of `purchase_last7_total`. Predictions and every metric are
unaffected; coefficient-level readings are not effect sizes.

### 3.2 Limitations

1. **The gain is unstable.** −88.9% in the test week from 2 February, −54.7% in the validation
   week from 8 December, and −9.9% (seen) on the two-month robustness check. Most of the
   validation gain comes from the week after New Year and from smartphones.
2. **The model chosen on validation is not the best on test.** Nine entries, including the
   28-day weekly average, score below it in February. The random forest (log-ratio, L28,
   w = 0.1) gives a smaller but much steadier gain and is the reference to quote next to it.
3. **Test weeks were looked at.** The idea of shrinking towards last week came partly from
   inspecting test weeks, and the test split was rescored once after the selection changed, so
   the test score is not fully independent of the model choice.
4. **Ablations use a single fit.** E2–E7 fit once before the validation period while the model
   selection refits at every origin, so ablation sizes do not transfer to the final model.
5. **The evaluated model is not the deployed model.** `models/model_card.json` records a refit
   on all five months (37,076 windows, targets up to 2020-02-29). The validation and test
   numbers describe the rolling and pre-February fits; the deployed artefact's own error is not
   measured.
6. **The grid is weekly and Saturday-anchored**, so nothing here speaks to within-week accuracy.

### 3.3 Conclusion

Last week's purchases are hard to beat seven days ahead. A linear relative-target model shrunk
40% of the way from last week beats it on the validation weeks (+18.7%) and on the test weeks
(+7.5%), on about three quarters of the categories. The gain is real on average but fragile: it
comes from a few weeks and one dominant category, it turns into an 89% loss in one test week,
and it disappears on the two-month data. A steadier option with a small gain exists (random
forest, w = 0.1). The practical message is to show the forecast next to last week and the
four-week average, and to treat the model as a correction to those references rather than a
replacement.

---

## 4. Slide 7 — M6 content

Title: **Evaluation: baseline-relative, and how stable**

- Validation: **88.31 MAE vs 108.58 baseline A (+18.7%)**; 71.7% of 427 categories beat the
  baseline; seen +20.5%, held out +6.6%.
- Test: **298.73 MAE vs 322.98 (+7.5%)**; seen +6.7%, held out +18.0%; nine entries, led by
  XGBoost and the 28-day average, score lower in February.
- Instability: **−89% in the week from 2 February**, **−9.9% on the two-month check**;
  smartphones carry 30% (val) and 54% (test) of the error.
- Steadier reference: random forest, log-ratio, L28, w = 0.1 — +0.8% val, +3.5% test, worst
  week −9%.
- Ablations (single fit): target transform decisive (536 → 237); category identity helps
  (237 → 200); lookback 14 best when the model is not refit; behaviour ±.
- Intervals: 90% band covers 89% on validation but 63% in the worst week and 85% on test.

---

## Notes for the group (not part of the report text)

1. The text above is written in English in the report style and can be pasted into M1's
   combined draft. Validation and test numbers sit side by side; do not mix the columns.
2. Figures: §2.1 → `reports/figures/e1_model_comparison.png`; §2.5 → `e5_category_errors.png`;
   §3.1 → `feature_importance.png`. All three show validation data.
3. Keep the instability limitations (§3.2 no. 1 and 2) and the random forest reference; they
   answer the first questions a reviewer will ask.
4. Numbers in the earlier version of this file (final 104.96 / +1.66% on validation, 299.79 /
   +7.18% on test, linear log-ratio w = 0.1) belong to the superseded configuration and must not
   be quoted.
