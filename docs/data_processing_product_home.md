# Product-home category assignment (Oct 2019 - Feb 2020)

This document explains how the five-month daily category table
`data/processed/daily_product_home_2019Oct-2020Feb.csv` is built, why it replaces the
earlier `9000xxx` linked-ID grouping, and how well it covers the raw data.

Code: `src/demandlens/data/product_home.py`, `scripts/build_product_home.py`.
Configuration: `config/product_home.yaml`. Tests: `tests/test_product_home.py`.

## 1. Problem: the December 2019 category re-organisation

The multi-category store data (REES46) has one row per event with `product_id`,
`category_id` and `category_code`. Kaggle hosts October and November 2019; December
2019 onwards is only on the REES46 open-data site. This project uses October 2019 to
February 2020.

In December 2019 the store re-organised its category IDs:

- products moved to new category IDs, and old IDs were reused for other products;
- the `category_code` names attached to post-December IDs are unreliable. Smartphones,
  for example, moved to a new ID whose code reads `construction.tools.light`, and the
  old smartphone ID dropped from about 12,755 to 195 purchases per day.

Neither the IDs nor the names can be followed across December on their own.

The earlier fix (IDs `9000xxx`; its files `category_id_mapping.csv` and
`daily_groups_5m.csv` are no longer in the repo, and the comparison below was computed
before they were removed) linked an old ID to a new ID when at least 5% of events flowed between them in either
direction, then merged every connected group. Because the rule was weak and
transitive, it chained unrelated categories together: 32 eligible groups carried
several names (for example notebook | headphone | pillow | bicycle).

## 2. Method

The product ID is stable across the re-organisation, so the product is used as the key.

1. **Home.** Every product seen in October or November 2019 gets one home category:
   the category ID with the most events (view + cart + purchase) for that product in
   those two months. Ties go to more purchases, then to the smaller ID.
2. **Attribution.** Every event of that product, in any month, is counted under its home.
3. **New products.** A product first seen in December or later has no home. For each
   post-December category ID, the events of known products are split by home. If one
   home holds at least 80% of them, the new products in that ID inherit that home;
   otherwise their events are dropped.
4. **Names.** A category's name is its most frequent `category_code` in October and
   November only. Post-December codes are never used. The top three brands are kept
   to label categories that have no name.
5. **Eligibility.** A category is eligible when it has data on all 152 days, at least 7
   purchases in October 2019, and an estimated dropped share (below) of at most 20%.
6. **Split.** `g10` / `g20` are the categories selected in M3 (`config/config.yaml`),
   which are original IDs and carry over unchanged. 30% of the remaining eligible
   categories are held out (seed 42) and never used for training; the rest are "seen".

Each resulting category is exactly one original pre-December category, with its
original ID and original name. The table keeps the standard daily contract
(`date, category_id, category_code, views, cart, purchase`), so the existing window,
feature, baseline and model code reads it unchanged.

Event rules are the same as the M2 pipeline (`src/demandlens/data/aggregate.py`):
view, cart and purchase only; date = UTC date of `event_time`.

## 3. Checks

**Agreement with the original two-month table.** For October and November the
product-level aggregates, summed by the category on each event, equal
`data/processed/daily_all_categories.csv` exactly, for every (date, category) pair.
Within those two months every product stayed in a single category (206,876 products,
690 categories), so attributing by home changes nothing there. All differences from
the earlier two-month data come from December onwards.

**Raw totals.** No raw row had an invalid date, category or product ID. For every
month, home + inherited + dropped events equal the raw view / cart / purchase totals
(`reports/tables/product_home/raw_stats_by_month.csv`; asserted in the build).

**Coverage** (`coverage_by_month.csv`), share of purchases:

| Month | Purchases | Via home | Inherited (new products) | Dropped |
|---|---:|---:|---:|---:|
| 2019-10 | 742,849 | 100% | 0% | 0% |
| 2019-11 | 916,939 | 100% | 0% | 0% |
| 2019-12 | 1,162,048 | 97.8% | 1.9% | 0.2% |
| 2020-01 | 835,007 | 94.5% | 4.8% | 0.7% |
| 2020-02 | 1,200,288 | 89.1% | 9.8% | 1.1% |

Of 1,130 post-December category IDs that contain new products, 841 met the 80% rule;
they hold 89% of new-product purchases (`new_category_resolution.csv`).

**Per-category loss** (`dropped_share_by_category.csv`). Dropped products are charged
to the most likely home (the top home of the category ID they appeared in). 57
categories lose more than 20% of their post-December purchases this way. 33 of them
meet the other eligibility rules and are excluded, because their series would show an
artificial decline: 460 categories pass the other rules, 427 remain.

**Threshold sensitivity** (`threshold_sensitivity.csv`):

| Threshold | Dropped share after Dec | Eligible categories |
|---:|---:|---:|
| 70% | 0.5% | 436 |
| 80% (used) | 0.7% | 427 |
| 90% | 0.9% | 418 |

**Continuity** (`continuity_top30.csv`). For the 30 largest categories, no ratio of
December to November mean daily purchases falls outside 0.33-3. Smartphones, for
example: 12,755 (Nov), 16,865 (Dec), 13,517 (Jan), 20,268 (Feb) purchases per day.

## 4. Comparison with the linked-ID grouping

`old_vs_new_grouping.csv`:

| | Linked IDs `9000xxx` (legacy) | Product home (new) |
|---|---:|---:|
| Eligible categories | 318 | 427 |
| Mixed-name categories | 32 | 0 |
| Eligible purchases / all purchases | 98.0% | 98.6% |
| Named categories / purchase share | 155 / 83.9% | 170 / 78.3% |

The legacy named share is higher only because merged groups inherited a name from any
member; those names are mixed. The new names each describe exactly one category.

## 5. Outputs

| File | Content |
|---|---|
| `data/processed/daily_product_home_2019Oct-2020Feb.csv` | Daily table, all 690 home categories, 152 days |
| `data/processed/category_names.csv` | Name, top brands, product count, purchase share, eligibility and split per category |
| `data/processed/categories_for_website.csv` | Eligible categories with a readable display name |
| `config/category_split_product_home.json` | eligible / g10 / g20 / seen / held_out |
| `reports/tables/product_home/*.csv` | The checks above and the model results |
| `data/interim/product_home/` (git-ignored) | Product-level monthly aggregates and product homes |

Rebuild from scratch (about 12 GB download, then about 25 minutes of aggregation,
1 minute of build and 40 minutes of training):

```
python scripts/build_product_home.py download
python scripts/build_product_home.py aggregate --jobs 3
python scripts/build_product_home.py build
python scripts/train_all.py          # run_models.py, then run_shrink.py
python scripts/experiments/product_home/run_models.py --profile two_month
```

## 6. Limitations

- New products whose post-December category mixes several homes are dropped
  (at most 1.1% of a month's purchases).
- Products that genuinely changed category after November stay in their original
  category. The method describes the store's pre-December category structure.
- 257 of the 427 eligible categories have no `category_code` in the raw data; they are
  identified by ID and top brands.
- The window ends on 29 February 2020 to avoid COVID-19 effects in March and April.
- Public holidays are not used: the five-month runs pass an empty holiday list, so the
  `cal_target_holiday` feature is always 0. Christmas, New Year and the February
  promotions enter the model only through the detected site-wide promotion and outage days.
- Only purchase outages are detected. Site-wide views drop to 9% of normal on
  27 February 2020 (57% and 72% on 28-29 February; `site_events.csv`) and are not
  flagged or imputed. No validation or test input window includes these days, but a
  forecast made from them would see unusually low view counts.

## 7. Modelling results

Script: `scripts/experiments/product_home/run_models.py`. One global model for all
categories, trained on the 299 "seen" categories; the 128 "held-out" categories are
never used for training. Rolling-origin CV uses 8 weekly origins (30 Nov 2019 -
18 Jan 2020); the test uses the 4 February 2020 origins. Baseline A = last week's
purchases, baseline B = weekly average over the lookback. Site-wide promotion days (36)
and outage days (15 Nov, 1-2 Jan) are detected from the data. A day is compared with
the median of the previous 15 days only, so the detection never reads later days.
Outage-day purchases are imputed from the views-to-purchase rate of the previous 7 days.
9 models x 4 target types x 3 lookbacks were compared. Six model families were then
tuned: XGBoost, LightGBM and CatBoost, plus the three best other families that have
hyperparameters (decision tree, AdaBoost, SVR) (`cv_summary.csv`, `cv_all_configs.csv`,
`test_summary.csv`; tuning in `reports/tables/e6_tuning_results.csv`). Tuning and model
selection use only the `none` and `input` promotion sets; the `all` set, which also counts
the promotion days inside the target week, is not a candidate because a forecaster does
not know that count.

Improvement in MAE over baseline A (positive = better), seen / held-out categories:

| Configuration | CV Dec-Jan | Test Feb |
|---|---:|---:|
| CatBoost, log-ratio target, lookback 14 (lowest CV MAE) | -2% / -3% | +21% / +20% |
| Linear regression, relative target, lookback 7 | -19% / -27% | +11% / +20% |
| Baseline B, 28-day weekly average | -61% / -45% | +25% / +14% |

Findings:

- In the December-January CV period (Christmas peak, New Year outage), no model beats
  "same as last week". The tuned CatBoost model is the configuration closest to it.
- In February, most models beat last week, but so does the plain 4-week average
  (+25%): the gain there comes mainly from smoothing a promotion-heavy month.
- XGBoost, random forest and SVR are the best on the February test weeks
  (+22% to +25% on seen categories) but worse than last week in CV. On the original
  two-month data the linear log-ratio model with a 14-day lookback is the best
  configuration (+26% / +26%). Rankings depend on the period and the lookback, so they
  cannot be selected without looking at test results.
- Among unshrunk models, the rule (lowest CV MAE on seen categories) picks the CatBoost
  model (depth 6, 500 iterations, learning rate 0.1, MAE loss), log-ratio target,
  lookback 14. The final model is chosen after the shrinkage step below.

**Week-by-week view.** Pooled scores hide large weekly swings. The final model below
ranges from -55% to +71% against last week across the seven CV weeks, and from -89% to
+23% across the four test weeks. Smartphones carry about half of the test error and a
third of the CV error, so one category drives most of these swings.

**Shrinking towards last week** (`scripts/experiments/product_home/run_shrink.py`,
`shrink_cv.csv`, `shrink_test.csv`). Forecast = last week + w x (model - last week),
with w in 0.0-1.0 (w = 0 is baseline A). The model and w were chosen on the CV only;
the pair was then scored once on the test:

| | CV Dec-Jan | Test Feb | Categories beating last week (test) |
|---|---:|---:|---:|
| CatBoost, w = 1 | -2% / -3% | +21% / +20% | 80% / 73% |
| Linear relative, w = 0.4 (chosen) | +20.5% / +6.6% | +6.7% / +18.0% | 76% / 78% |
| Random forest, log-ratio, lookback 28, w = 0.1 | +1.0% / -0.7% | +3.5% / +3.2% | 93% / 89% |

The shrunk linear model has the lowest CV MAE. Its CV gain comes mostly from the week
after New Year (origin 4 January, +71%), and in the test week from 2 February it is 89%
worse than last week because it forecast a 12% rise for smartphones that did not happen.
The CV-optimal weight is 0.4 for CatBoost, 0.1 for LightGBM, 0.1 for random forest and 0
(no model contribution) for AdaBoost, XGBoost, SVR, KNN and the decision tree. The shrunk
random forest is the steadier alternative: its gain is small, but its worst week is 9.2%
worse than last week, against 89% for the chosen pair (`reports/tables/stability_by_origin.csv`).

**Scope.** The requirements name KNN, decision tree and random forest as the models. Linear
regression, SVR, AdaBoost, XGBoost, LightGBM and CatBoost were added as an extension.
With shrinkage, the CV-optimal weight is 0 for KNN and the decision tree. Random forest
with w = 0.1 is +1.0% better than last week on seen categories in CV and 0.7% worse on
held-out ones, so none of the three required models clearly beats last week in the
validation period.

**Final model.** The CV-chosen pair, `forecast = last week + 0.4 x (linear regression,
relative target, lookback 7, input-window promotion features - last week)`, is refit
on all seen-category windows and saved as `models/final_model.joblib` with
`models/model_card.json` (`ShrinkToLastWeekRegressor`; the website predictor loads it
unchanged). Because it moves only 40% away from last week, it follows sharp swings
slowly: for smartphones in 23-29 February it forecasts 163,976 against an actual 94,719
after a promotion week of 146,324. The website should therefore show it next to the two
baselines the predictor already returns.

Note that the idea
of shrinking was motivated by an earlier experiment and by inspecting test weeks, so
the test score is not entirely untouched by the decision to try it.

**Known limitations, left unchanged.** At lookback 7, nine of the 20 input columns are
constant in every window, and `purchase_last14_total` and `purchase_last7_avg` are exact
functions of `purchase_last7_total` (M6 audit in `docs/evaluation_protocol.md`). The
linear regression is not penalised, so its coefficients are not unique and should not
be read as effect sizes. Its forecasts are unique: every window, including the test
weeks, satisfies the same constraints as the training windows (checked numerically), so
every least-squares solution gives the same forecast. The log-ratio target maps
forecasts back with `expm1`, which multiplies last week's purchases by an unbounded
factor; the final model uses the relative target and is not affected. The `all` event
set, which counts detected promotion days inside the forecast week itself, is no longer
used in tuning or model selection, so no compared configuration uses it.

**Robustness check on unmodified data.** `run_models.py --profile two_month` repeats
stage 1 and the test on the original `daily_all_categories.csv` (468 eligible
categories, lookbacks 7 and 14, test origins 16 and 23 November, so the test weeks are
17-30 November; `reports/tables/product_home/two_month_check/`). It also scores the
final model (row `final`): -9.9% on seen and -4.0% on held-out categories, better than
last week on 40% / 42% of categories, +9% and -19% in the two test weeks. The best
two-month configuration is the linear log-ratio model with a 14-day lookback
(+26% / +26%). As on the five-month data, last week is hard to beat on average and the
ranking of the models depends on the period. The final model does not carry over to
the two-month data, so its five-month gain should not be read as a general result.
