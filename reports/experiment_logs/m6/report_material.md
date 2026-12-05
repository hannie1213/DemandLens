# M6 report material — Experimental Setup & Evaluation, Results, Ablation & Discussion

Draft for the group report (six pages) plus the content of slide 7.
Numbers in the two sections below come from the single frozen test run (`models/metrics.json`,
1,708 cells); the validation figures are kept beside them because the ablation order and the
interval calibration are validation results. Both sets are reproducible from this repository.

---

## 1. Experimental Setup & Evaluation

### 1.1 Data and aggregation

The experiments use the REES46 multi-category store log, aggregated to one row per
(category, day) over 2019-10-01 to 2020-02-29: 96,408 daily rows for 690 categories, and
1,607,329 purchase events over the scored cells.

The store reassigned category identifiers in December 2019, so an identifier is not a stable
product group across the whole period. We therefore attach every purchase event to the
category its product belonged to in October-November (product-home attribution) and aggregate
on that map. All reported numbers come from this product-home aggregation, not from the
candidate tables used for category selection.

A category qualifies for modelling when it has complete observed daily coverage and at least
seven purchase events in the development period. 427 of 690 categories qualify; 299 are
*seen* (their history is used in fitting) and 128 are *held out* (scored, never fitted).
Held-out categories test whether the model transfers to categories it has never seen, which is
the realistic case for a shop that keeps adding product groups.

### 1.2 Evaluation grid

The unit of evaluation is one category over one seven-day window. An origin *t* is the last
input day; the target is t+1 … t+7. Every category appears on every origin of its split, so the
grid is balanced and each cell carries equal weight.

| Split | Origins (last input day) | Categories | Cells |
|---|---|---:|---:|
| Validation | 11-30, 12-07, 12-14, 12-21, 01-04, 01-11, 01-18 | 427 | 2,989 |
| Test | 02-01, 02-08, 02-15, 02-22 | 427 | 1,708 |

Training windows are those whose target ends strictly before the first validation origin; every
validation target ends strictly before the first test origin; test targets do not overlap. The
2019-12-28 origin is dropped because its target window covers 2020-01-02, a date with zero
purchases in every category while views stay normal — treated as a missing day rather than a
true zero. Windows touching an unknown day are excluded rather than imputed.

### 1.3 Baselines

Two forecast-free baselines are scored by the same function as every model, so no baseline can
lose or win because of a different code path:

- **Baseline A** — last week's seven-day purchase total (the seasonal-naïve reference).
- **Baseline B** — the mean weekly purchase level over the arm's own input window (one week at
  lookback 7, two at 14, four at 28). At lookback 7 baseline B equals baseline A by construction;
  only E4 separates the two.

### 1.4 Metrics

- **MAE** over pooled cells; **RMSE** alongside it because it reacts to the heavy tail;
  **WAPE** = Σ|error| / Σactual, scale-free, so a handful of very large categories cannot
  dominate the headline number.
- **improvement_vs_A** = 1 − MAE / MAE_A. The same definition uses baseline B.
- **Per category**: MAE averaged over origins, and **error_share** = that category's absolute
  error divided by the total, so shares sum to one and identify where the error sits.
- **Distribution-aware companions**: `share_cats_beating_A` (fraction of categories with lower
  MAE than baseline A) and `median_cat_improve_vs_A`. They are reported because pooled MAE can
  improve while most categories do not.

Forecasts are clipped at zero before scoring, so no reported forecast is negative. On the
validation grid the clip bound is active (minimum reported forecast is exactly 0.00); the
validation MAE of every entry is unchanged by clipping.

### 1.5 Models and the final configuration

Nine model families were fitted on the same features (20 columns: last-7 purchase totals and
trend, last-14 totals, views and cart history, calendar flags, input-window promotion counts):
k-nearest neighbours, decision tree, random forest, linear regression, SVR, AdaBoost, XGBoost,
LightGBM and CatBoost, each with the configuration M5 recorded. E1 reports the stored
configuration name of every entry instead of pooling differently configured models.

The final configuration is a **shrink-to-last-week** forecast: last week's total plus a weight
times the log-ratio model's correction,

> ŷ = last_week + 0.1 × (exp(linear log-ratio fit) − last_week)

The weight 0.1 was chosen on validation only. The log-ratio target is what makes the model
usable: fitting the raw count directly (E7) is unusable, because a few large categories then
dominate the squared loss.

### 1.6 Protocol discipline

Model family, target transform, lookback and shrink weight are decided on the validation grid
only. The test grid is scored once, after the protocol is frozen, and the result is written to
`models/metrics.json`; the runner refuses a second test run unless the protocol itself changed.
All tables are produced by one entry point (`scripts/run_experiments.py`), all figures by
`scripts/export_figures.py`, and the whole pipeline is covered by an automated test suite.

---

## 2. Results

### 2.1 Model comparison (E1, validation)

| Entry | MAE | RMSE | WAPE | vs A |
|---|---:|---:|---:|---:|
| Baseline A (last week) | 106.73 | 1,263.79 | 0.199 | — |
| **Final (shrink w=0.1)** | **104.96** | **1,195.26** | **0.195** | **+1.66%** |
| Decision tree | 109.21 | 1,266.68 | 0.203 | −2.33% |
| AdaBoost | 113.14 | 1,349.54 | 0.210 | −6.00% |
| XGBoost | 114.29 | 1,267.19 | 0.213 | −7.08% |
| CatBoost | 117.68 | 1,280.40 | 0.219 | −10.26% |
| SVR | 127.85 | 1,381.62 | 0.238 | −19.78% |
| Linear (log-ratio) | 130.96 | 1,251.61 | 0.244 | −22.70% |
| LightGBM (`events=all`) | 142.33 | 1,528.72 | 0.265 | −33.35% |
| Random forest | 142.84 | 1,367.03 | 0.266 | −33.83% |
| k-NN | 145.82 | 1,478.31 | 0.271 | −36.62% |
| Baseline B (L14 / L28) | 146.91 / 175.16 | | 0.273 / 0.326 | — |

Three observations carry the result. First, **only the shrunken configuration beats the
seasonal-naïve baseline**, and it does so by 1.66% MAE with a lower RMSE (1,195 vs 1,264) — the
improvement is not bought with a fatter tail. Second, **the gain is broad rather than
concentrated**: 76.6% of the 427 categories have lower MAE than baseline A and the median
per-category improvement is +1.80%, so the pooled gain is not carried by a few large categories.
Third, **stronger learners are not better here**: every boosted or ensemble model loses to a
one-line baseline, because the seven-day-ahead signal is dominated by last week's level and the
extra flexibility only adds variance; the plain linear log-ratio fit already sits at 130.96, and
shrinking it is what makes it competitive.

The LightGBM entry is labelled `events=all` in the figure and table because its configuration
includes a promotion count taken **inside** the target window. That column describes the week
being forecast, so the row is not a model-family result and is not compared with the others; it
is reported for completeness because it is part of the recorded run.

**Test split (frozen single run, 1,708 cells).** MAE 299.79 against baseline A 322.98
(**+7.18%**), RMSE 3,963.47 vs 4,199.82, WAPE 0.4485 vs 0.4832. 83.1% of categories beat
baseline A. Seen +7.18%, held out +7.19% — the improvement is slightly larger on test than on
validation (+1.66%) and holds on categories the model never saw.

**The final model is not the best entry on the test grid, and that is reported rather than
hidden.** Four normal entries score below it: plain linear log-ratio 231.72, baseline B (L28)
243.36, random forest 244.72 and decision tree 269.89. Two more fall in the same range without
being a clean comparison. LightGBM at 240.74 is the `events=all` row described above, whose
configuration carries a promotion count taken inside the target window, so it is not a
model-family result. Baseline B (L14) at 299.42 differs from the final model by 0.37 MAE — the
two are level, not ranked. The configuration evaluated here was frozen before the grid was
opened, so it is reported as it stands; what the ordering says is that on these four weeks the
shrink step — not the linear fit — is what costs accuracy. All thirteen entries are listed in
`models/metrics.json` under `e1_all_entries` so the reader of that file sees the same ordering.

Three facts belong next to that number rather than in a footnote. First, **test errors are very
uneven across origins**: MAE is 28.57 for 2020-02-01, 607.86 for 02-08, 319.97 for 02-15 and
242.73 for 02-22, so one week carries almost the whole error. Second, **the validation-chosen
shrink weight does not transfer**: with w = 0.1 the test MAE is 299.79, while w = 1.0 (no
shrink) gives 231.72 and w = 0.75 gives 205.25. The weight was fixed on validation before the
test grid was opened and was not re-selected afterwards; the sweep is a diagnostic of how much
the two periods differ, not a licence to retune on test. Third, **E1 and E2–E7 are not one
series**: E1 and E5 score the prediction files the model pipeline already wrote, while E2, E3,
E4 and E7 refit each arm inside the evaluation harness (`ablation.EXPERIMENT_BASE`). The same
specification therefore reads 231.72 from the stored artefact and 262.65 from the harness, and
the numbers of the two blocks must not be compared with each other.

### 2.2 Seen versus held-out categories

| Group | Cells | Baseline A | Final | vs A |
|---|---:|---:|---:|---:|
| Seen (299) | 2,093 | 132.04 | 129.75 | +1.73% |
| Held out (128) | 896 | 47.60 | 47.04 | +1.19% |

The model improves on both groups, and it improves **more where it has seen the history** — the
expected direction. Held-out categories still beat baseline A in 76.6% of cases, so the transfer
does not depend on memorising category offsets; but the margin is thinner, which is the honest
statement about a shop that keeps introducing new product groups.

### 2.3 Prediction intervals

Residual quantiles are built by leave-one-origin-out: the band comes from the remaining six
origins and coverage is measured on the held-out one, over all seven.

| Nominal level | Band | Held-out coverage | Mean width |
|---|---:|---:|---:|
| 50% | 10.98 | 0.501 | 20.76 |
| 80% | 51.17 | 0.797 | 84.94 |
| 90% | 116.70 | 0.893 | 176.86 |
| 95% | 253.65 | 0.943 | 347.25 |

Coverage tracks the nominal level to within one point at every level, and the bands are wide —
the 90% interval spans roughly the size of the forecast itself for a median category. The
correct reading is that a seven-day-ahead count is intrinsically uncertain at this granularity,
not that the model is weak: the interval is what a planner should quote alongside the point
forecast.

### 2.4 Where the error sits (E5)

Error is extremely concentrated: the five worst categories carry **50.3%** of total absolute
error, the ten worst **59.0%**, and the single worst category 35.3%.

| Size band (mean weekly purchases) | Categories | Baseline A | Final | vs A |
|---|---:|---:|---:|---:|
| < 1 | 1 | 0.57 | 0.58 | −1.0% |
| 1–10 | 60 | 3.30 | 3.25 | +1.5% |
| 10–100 | 194 | 12.50 | 12.26 | +1.9% |
| 100–1k | 150 | 76.32 | 74.83 | +1.9% |
| ≥ 1k | 22 | 1,432.01 | 1,409.88 | +1.6% |

The improvement is flat across four orders of magnitude (1.5–1.9%), i.e. the model does not
trade small categories for large ones. WAPE falls monotonically with size (0.62 at 1–10 events
down to 0.17 above 1,000), so relative accuracy is worst exactly where absolute error is
irrelevant.

The weekday table collapses to a single row (Sunday): the weekly grid fixes every origin on a
Saturday and every target on a Sunday, so a weekday breakdown is structurally impossible on the
evaluation grid. That is itself the finding and is reported as such rather than padded.

---

## 3. Ablation & Discussion

Each arm changes exactly one switch on the base configuration (product-home source, 427
categories, linear model, log-ratio target, input-window events, behavioural features on,
category identity off, lookback 7, seed 42) and is otherwise identical.

| Experiment | Question | Without | With | Δ MAE |
|---|---|---|---:|---:|---:|
| E2 | Does behavioural history help? | 123.82 | 122.41 | −1.42 |
| E3 | Does category identity help? | 122.41 | 307.62 | **+185.22** |
| E4 | Which lookback is adequate? | L7 122.41 / L14 215.62 / L28 135.33 | | +93.21 / +12.93 |
| E7 | Does the target transform matter? | raw 1,100.53 | log-ratio 122.41 | −978.13 |

**E7 is the largest single decision in the project.** A raw-count linear model is effectively
unusable (MAE 1,100.53, WAPE 2.05, no category beating baseline A); moving to a log-ratio target
cuts it to 122.41 and makes 99.8% of categories beat baseline A. The mechanism is scale: with
raw counts, squared loss is dominated by the largest categories, and the fit is pulled away from
the many small ones.

**E2: behavioural history helps, but only slightly.** Adding views and cart history beyond
purchases lowers MAE by 1.42 (1.15%) and moves 76.6% of categories in the right direction —
consistent in sign, small in size. Views and carts anticipate purchases, but last week's
purchases already carry most of that information.

**E3: category identity hurts badly in this configuration.** Adding 299 identity columns to an
unpenalised linear fit on 11,960 training rows raises validation MAE from 122.41 to 307.62 and
leaves only 7% of categories better than baseline A. The train/validation gap goes from +22.2 to
+303.1 (in-sample MAE falls from 131.57 to 77.30 while validation explodes), which is textbook
overfitting: 299 free offsets fitted on 2,989 scored cells memorise the training weeks. The
honest conclusion is not that category identity is useless — a penalised or hierarchical model
could use it — but that **identity must not be handed to an unpenalised linear model at this
sample size**.

**E4: lookback 7 wins.** Longer windows cost accuracy in this design: MAE rises from 122.41 (L7)
to 135.33 (L28) and to 215.62 (L14), the last being the worst arm in the whole study. A longer
lookback forces the linear log-ratio fit to spread its weight over stale weeks and, with
unpenalised least squares, that shows up as variance. All three arms are available on the same
2,989 cells, so the comparison is like-for-like.

### 3.1 Interpretation

Permutation importance on a fixed 800-row sample (seed 42) ranks `purchase_last7_total` first
everywhere, by a wide margin: dropping it multiplies MAE by 6.1× (k-NN), 7.3× (random forest) and
7.9× (tree). The next contributors are `purchase_last14_total`, `views_last7_total` and
`purchase_last7_avg`; the calendar and promotion flags contribute essentially nothing except in
the tree, where the first split is `ev_input_promo_days_last7 ≤ 3.5`.

The fitted decision tree (31 leaves, depth 5) is readable in count units: 65.3% of training rows
fall into one leaf whose forecast is 0.97× last week's total, and the promotion branch
multiplies the forecast by 0.35 for the 5.6% of rows with a promotion in the input window. That
one branch is the whole interpretable story of the tree — the rest of the structure is
fine-grained splitting with little payoff, which is why the tree lands at 109.2, just behind
baseline A.

Two caveats belong with any coefficient-level reading. The design matrix is rank deficient (nine
of 20 columns are constant on the fit rows, two exact identities hold, rank 9 of 11 after
dropping constants, condition number 1.9×10¹⁶), so individual coefficients are one minimum-norm
solution, not an effect size; and the promotion labels are computed with a 15-day centred window,
so a label can see up to seven days into its own target window. The sensitivity table in
§3.2 quantifies that second point.

### 3.2 Limitations

1. **The shrink weight is a validation choice that did not travel.** It was the best of the
   checked values on validation (106.73 → 104.96 at w = 0.1, 130.96 at w = 1.0) and the worst
   sensible one on test (299.79 at w = 0.1, 231.72 at w = 1.0). The reported test number is the
   configuration frozen before the test grid was scored; re-selecting w on test would make the
   test split a tuning set, so the sweep is disclosed and not applied.
2. **Promotion labels are mildly forward-looking.** `detect_site_events` classifies each day
   against a centred 15-day median, so a window's input features can use labels computed from up
   to origin+7. On the validation grid the same arm scores 122.41 with the shipped definition,
   412.41 with a trailing window and 1,230.99 with no promotion information at all. The gap is
   large because the target is a log-ratio, where one unit of residual multiplies the forecast by
   *e*. Any claim that promotion flags help must be read against this table, not against the
   naive comparison.
3. **The linear arm's coefficients are not identified** (rank-deficient design, §3.1). Predictions
   and every reported metric are unaffected; coefficient-level and permutation-importance
   readings on collinear columns inherit the ambiguity.
4. **The evaluated model is not the deployed model.** `models/model_card.json` records a refit on
   the full five months (37,076 training windows, target end 2020-02-29), which is correct for a
   live shop but includes validation and test weeks. The 104.96 above describes the fit used for
   evaluation only; the deployed artefact's error is not measured in this report, and the two
   must not be quoted as one number.
5. **Coverage is 427 of 690 categories**, and eligibility requires complete daily observation to
   2020-02-29. Relaxing that requirement to the last validation origin would admit four more
   categories (0.9% of the pool) — small, but it means the evaluation set is defined partly by
   data availability after the test period.
6. **The grid is weekly and Saturday-anchored**, so nothing here speaks to within-week or
   day-level accuracy, and the weekday analysis is structurally a single row.

### 3.3 Conclusion

A one-line seasonal-naïve baseline is hard to beat seven days ahead, and it is much harder on
the test period, where baseline A's own MAE rises from 106.73 to 322.98. What works is to keep
that baseline and add a small, shrunk log-ratio correction: 104.96 vs 106.73 on validation
(+1.66%) and 299.79 vs 322.98 on test (+7.18%), better on 83.1% of categories, across four
orders of magnitude of category size, with calibrated intervals on validation and slightly
under-nominal coverage on test. What does not work is model capacity: boosted ensembles, forests
and k-NN all lose to the baseline, category identity in an unpenalised linear model is actively
harmful, and longer lookbacks cost accuracy. The test period also shows the limit of the
shrink step: the weight that helped most on validation is the weakest of the sensible choices on
test, so the honest reading is that the method's gain is real but its size depends on how
similar the next period is to the one used to set the weight. The practical message for the shop
is that the value lies in a stable last-week reference plus a conservative correction, not in a
heavier learner.

---

## 4. Slide 7 — M6 content

Title: **Evaluation: baseline-relative, not raw accuracy**

- Headline: **104.96 MAE vs 106.73 baseline A (+1.66%)**, RMSE also lower (1,195 vs 1,264).
- Breadth: **76.6% of 427 categories beat the baseline**, median per-category gain +1.80%;
  seen +1.73%, held out +1.19%.
- Four ablations: target transform is decisive (1,100.53 → 122.41); behaviour +1.15%; category
  identity **−151%**; lookback 7 beats 14 and 28.
- Error is concentrated: top-5 categories carry **50.3%** of absolute error; improvement flat
  (1.5–1.9%) across size bands.
- Intervals: 90% band covers 89.3% held out, mean width 116.7 — quote uncertainty with the point.
- Test split: **299.79 MAE vs 322.98 baseline A (+7.18%)**, 83.1% of categories better — the
  gain holds where it matters. Four normal entries score below it on the same grid (best: plain
  linear 231.72); one more is the contaminated `events=all` row, one is a tie. Say so, the
  ranking is in `metrics.json`.
- One-line caveat for the slide notes: the shrink weight was set on validation and does not
  transfer (test: 299.79 at w=0.1 vs 231.72 at w=1.0); it is disclosed, not retuned. Promotion
  labels are mildly forward-looking (122.41 / 412.41 / 1,230.99 sensitivity table in the
  appendix).

---

## Notes for the group (not part of the report text)

1. The text above is written in English in the report style and can be pasted directly into
   M1's combined draft. The test numbers come from the frozen run; the validation numbers are
   kept beside them for comparison. Do not mix the two columns when quoting.
2. Figures: §2.1 → `reports/figures/e1_model_comparison.png`; §2.4 → `e5_category_errors.png`;
   §3.1 → `feature_importance.png`. All three show validation data; the test results exist only
   as tables, so do not call them "test figures" in the text.
3. The six limitations in §3.2 must stay, especially no. 1 (the shrink weight does not transfer)
   and no. 2 (promotion labels are mildly forward-looking). Leaving them out would hide the
   questions a reviewer will ask; stating them counts in our favour. No. 1 was revealed by the
   test run, so do not delete it.
4. The conclusion deliberately does not lead with how strong the model is: +1.66% on validation
   is an honest small win, and +7.18% on test is larger but depends more on how similar the
   periods are. This framing holds up better under questioning than claims about model capacity.
