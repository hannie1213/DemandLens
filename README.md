# DemandLens

Forecast next week's purchase events for an e-commerce product category from its recent daily views, add-to-cart events and purchases.

Given the last 14 days of `views`, `cart` and `purchase` counts for a category, DemandLens predicts the total number of purchase events in the following 7 days. It also returns two simple reference forecasts: last week's purchases and the average week over the last four weeks. One global model serves every category, including categories it was not trained on.

Purchase events are a proxy for short-term demand. They are not orders, units sold or SKU-level demand.

## Results

Data: a large multi-category online store, October 2019 to February 2020, 427 product categories. The model was selected on rolling validation weeks (December 2019 to January 2020) and scored on February 2020.

| | Validation, pooled | Validation, typical category | Test, pooled | Test, typical category | Categories beating "same as last week" (test) |
|---|---:|---:|---:|---:|---:|
| Categories used for training (299) | +6.0% (−1.4 to +21.0) | +2.9% | +4.9% (−0.4 to +12.5) | +5.7% | 91% |
| Categories never seen in training (128) | +2.1% (−0.9 to +6.6) | +3.0% | +6.7% (−0.7 to +14.1) | +5.1% | 87% |

Figures are the reduction in error relative to "same as last week". *Pooled* is the reduction in mean absolute error over all cells together; the model is selected on it, on the seen categories. *Typical category* is 1 − AvgRelMAE: each category's mean absolute error divided by that of "same as last week", averaged geometrically over categories, so every category counts the same. Smartphones alone carry 33% of the model's validation error and 51% of its test error, so the pooled figures lean on that one category. Brackets are 90% bootstrap intervals that resample both categories and weeks ([selection_bootstrap.csv](reports/tables/product_home/selection_bootstrap.csv)). The final model is

```
forecast = last week + 0.2 x (linear regression forecast - last week)
```

with a log-ratio target (log of next week over last week), a 14-day lookback and site-wide promotion features. The gain is small and unstable. Over the seven validation weeks it ranges from −8% to +35% (all categories), and in the test week from 2 February, a low-volume week, the model is 32% worse than last week. The 90% intervals of the pooled gain include zero in both periods. On the original, unmodified two-month data (test weeks 17-30 November 2019) the same model beats last week by 5.4% on seen categories and 5.8% on unseen ones. On this data no model beats "same as last week" by a large and steady margin; the best it gives is a small, unstable improvement.

Nine model families were compared: KNN, decision tree, random forest, linear regression, SVR, AdaBoost, XGBoost, LightGBM and CatBoost, each with four target types and 7-, 14- and 28-day lookbacks. Over the holiday validation weeks none of the 210 unshrunk configurations beats "same as last week" on the pooled error. Shrinking towards last week gives the best validation score, but the gain does not hold in every week or period. Show the forecast next to the two reference forecasts. Details: [docs/data_processing_product_home.md](docs/data_processing_product_home.md).

**Sensitivity to the selection score.** Selecting on the typical-category score instead of the pooled error picks the same model family with a larger weight: linear regression with a log-ratio target, a 14-day lookback and w = 0.4. It scores +3.5% / +3.5% (pooled / typical, seen) on validation and +9.3% / +10.8% on test, but its worst test week is 75% worse than last week instead of 32%. It is reported as a sensitivity analysis, not as the final model: the score was considered only after the test weeks had been scored. Its tables are in [reports/tables/product_home/sensitivity_avg_rel/](reports/tables/product_home/sensitivity_avg_rel/); `modelling.selection_metric: avg_rel_imp_A_seen` in `config/product_home.yaml` reproduces it.

**The month feature was removed.** An earlier version used the month of the target week as a number. With five months of data each month occurs once, so the linear model used it as a time index and extrapolated it into the validation and test weeks. That feature produced most of the earlier reported gain (+20.5% on validation, seen categories, for a relative-target model with a 7-day lookback and weight 0.4); without it the same configuration is 15.8% worse than last week. The feature was removed after the test weeks had been scored, following a review of the validation weeks one by one.

## Data

Source: the REES46 eCommerce behavior data from a multi-category store. October and November 2019 are on [Kaggle](https://www.kaggle.com/datasets/mkechinov/ecommerce-behavior-data-from-multi-category-store); December 2019 onwards is only on the REES46 open-data site (`https://data.rees46.com/datasets/marketplace/{month}.csv.gz`). A second dataset, the [Cosmetics Shop](https://www.kaggle.com/datasets/mkechinov/ecommerce-events-history-in-cosmetics-shop) event history, is prepared for comparison.

Raw events are aggregated to one row per category and UTC date: `date, category_id, category_code, views, cart, purchase`.

| Daily table | Period | Rows | Days | Categories |
|---|---|---:|---:|---:|
| `daily_product_home_2019Oct-2020Feb.csv` (main) | Oct 2019 - Feb 2020 | 96,408 | 152 | 690 |
| `daily_all_categories.csv` | Oct - Nov 2019 | 36,555 | 61 | 691 |
| `daily_all_categories_cosmetics.csv` | Oct 2019 - Feb 2020 | 63,546 | 152 | 525 |

**The December 2019 category re-organisation.** In December 2019 the store reused category IDs, and the category names on post-December IDs are unreliable. Smartphones, for example, moved to an ID named `construction.tools.light`. Category IDs therefore cannot be followed across that month.

**Product-home assignment.** Product IDs stay stable, so the main table is built around them:

- Every product gets one home category: the category holding most of its events in October and November 2019.
- All of its events in any month count under that home.
- A product first seen after November inherits a home only if at least 80% of the known products in its new category come from a single home. Otherwise it is dropped.
- Names come from October and November only.

Each resulting category is one original category with its original ID and name.

- October and November match the plain aggregation exactly, for every date and category.
- Dropped purchases: 0.2% (December), 0.7% (January), 1.1% (February).
- None of the 30 largest categories breaks between November and December.
- With an 80% threshold, 427 categories are eligible. Thresholds of 70% and 90% give 436 and 418.

**Eligible categories.** A category is eligible when it has:

- data on all 152 days,
- at least 7 purchases in October 2019,
- at most 20% of its post-December purchases estimated as dropped.

The 427 eligible categories cover 98.6% of purchases; 170 have a name, and the rest are labelled by their top brands. 128 eligible categories are held out from training to measure performance on unseen categories.

## Quick start

Requires Python 3.11 or newer (checked with 3.13).

```powershell
python -m pip install -r requirements.txt
$env:PYTHONPATH = (Join-Path $PWD 'src')      # bash: export PYTHONPATH="$PWD/src"
python -m pytest tests -q                     # 148 tests
```

Forecast with the trained model (`models/final_model.joblib`, 2 KB, rebuilt by `python scripts/train_all.py`):

```python
import pandas as pd
from demandlens.models.predict import load_model

predictor = load_model("models/final_model.joblib")
history = pd.read_csv("my_category.csv")   # date, category_id, views, cart, purchase; at least 14 days, 28 recommended
predictor.predict(history)                 # or predictor.predict(history, promo_days=["2020-05-20", ...])
# {category_id: {"forecast", "baseline_last_week", "baseline_weekly_average",
#                "target_start_date", "target_end_date", "warnings"}}
```

The predictor checks for missing columns, gaps in the dates, too few days, and negative or non-numeric counts. It also warns when last week's purchases fall outside the training range.

The weekly average uses up to the last 28 continuous days given and is `None` when fewer than 14 are given. Promotion days come from `promo_days` when it is passed. Otherwise the predictor uses the detected days stored in the model card for dates in the training period, and for later dates detects them from the uploaded history (all categories summed), using only earlier days. A day with fewer than 5 earlier days cannot be checked, and the forecast then carries the warning `promo_days_unknown`. Readable names for the eligible categories are in `data/processed/categories_for_website.csv`.

## Rebuild the dataset and model

These steps download about 12 GB of raw files into `data/raw/multi_store/`, which is git-ignored.

```powershell
python scripts/build_product_home.py download          # raw monthly files
python scripts/build_product_home.py aggregate --jobs 3 # product-level aggregates, ~25 min
python scripts/build_product_home.py build             # daily table, names, split, checks, ~1 min
python scripts/train_all.py                            # model comparison and final model, ~40 min
python scripts/experiments/product_home/run_models.py --profile two_month   # optional robustness check
```

`build` writes the data checks to `reports/tables/product_home/`. `train_all.py` writes:

- the model comparison to `reports/tables/product_home/`, including `selection_bootstrap.csv` (bootstrap intervals of every family's shrunk candidate and of the four-week average)
- tuning results to `reports/tables/e6_tuning_results.csv`
- validation and test predictions to `reports/predictions/`
- the model to `models/final_model.joblib`, with its description in `models/model_card.json`

The score that picks each family's configuration, the shrink weight and the final model is `modelling.selection_metric` in `config/product_home.yaml` (`mae_seen`, the pooled MAE on seen categories). The tables also report the typical-category score (`avg_rel_imp_A_*`). `modelling.report_separately` names categories that are also scored on their own and left out of an extra pooled score (smartphones).

`notebooks/05_baselines_models.ipynb` walks through the same model selection step by step: it reads the stage 1 and tuning tables, re-runs the selected configuration of every model family and checks the results against the saved tables.

`python scripts/run_eda_five_month.py` draws five exploratory figures of the 427 eligible categories over all 152 days into `reports/figures/`.

To run a single configuration, call the training engine directly. It trains on seen categories only and returns validation and test predictions with both baselines:

```python
from demandlens.models.train import train_and_predict
run = train_and_predict({"source": "product_home", "candidate": "eligible", "lookback": 7,
                         "model": "tree", "target": "relative", "events": "input",
                         "fit_scheme": "rolling"})
run["predictions"]   # split, category_id, y, y_pred, baseline_last_week, baseline_weekly_average, held_out
run["fits"]          # one record per fit: cutoff, n_train, last_target_end
```

`candidate` is `eligible`, `20` or `10`; `events` is `none`, `input` or `all`; `shrink` sets the weight towards last week. `fit_scheme="rolling"` fits the way model selection does: a new fit before every validation origin, on the windows whose target ends before it, and one fit before the first test origin for all test weeks. The ablations (E2, E3, E4, E7 in `scripts/run_experiments.py`) use it, and for the final configuration it reproduces the saved predictions in `reports/predictions/`. The default, `fit_scheme="once"`, fits a single time before the first validation origin.

## Two-month preparation pipeline

The October-November tables, the 10- and 20-category subsets and the sliding-window feature files come from an earlier pipeline. Notebooks 01-04 and the M2/M3 documents also describe this two-month data:

```powershell
python scripts/build_daily.py --dataset multi_store --months 2019-Oct 2019-Nov --project-root .
python scripts/select_categories.py                    # quality checks, 10/20-category subsets, calendar audit
python scripts/build_windows.py                        # windows for lookback 7, 14, 28
python scripts/build_features.py                       # window feature tables
python scripts/run_eda.py                              # October-only figures in reports/figures/two_month_dev/
```

`build_daily.py` reads `data/raw/<dataset>/<month>.csv` or downloads it from Kaggle (needs `pip install kagglehub`, which is not in `requirements.txt`). Add `--no-download --keep-raw` to use local files only. It keeps view, cart and purchase events, counts the rest separately, and never fills missing category-days with zero.

`select_categories.py --dataset cosmetics --require-ready` exits with an error on purpose. One selected cosmetics category has 71 unresolved days (`reports/tables/gap_review_cosmetics.csv`), so no cosmetics subset table is published.

## Project structure

```
config/
  config.yaml                      two-month datasets, category subsets, split settings
  product_home.yaml                five-month dataset, eligibility, split and modelling settings
  category_split_product_home.json eligible / seen / held-out categories
data/
  raw/, interim/                   raw files and intermediate aggregates (git-ignored)
  processed/                       daily tables, category names, window feature tables
src/demandlens/
  data/                            loading, aggregation, quality checks, category selection, product homes
  features/                        sliding windows, features, promotion and outage detection
  models/                          baselines, model registry, training, predictor
  evaluation/                      time splits and metrics (MAE, RMSE, WAPE, improvement over baselines)
scripts/                           pipeline entry points (see above)
  experiments/product_home/        model comparison (run_models.py) and final model selection (run_shrink.py)
models/                            final_model.joblib and model_card.json
reports/
  tables/                          data checks, category selection, model results
  predictions/                     validation and test predictions
  figures/                         five-month exploratory figures; two_month_dev/ holds the October-only ones
notebooks/                         raw inspection, aggregation, quality, EDA, windows and features, baselines and models
docs/                              data dictionary, feature dictionary, evaluation protocol, method write-ups
tests/                             aggregation, splits, leakage, product-home and model tests
```

## Documentation

| Document | Content |
|---|---|
| [docs/data_processing_product_home.md](docs/data_processing_product_home.md) | Five-month dataset, checks, model comparison and final model |
| [docs/data_dictionary.md](docs/data_dictionary.md) | Field definitions for the five-month and two-month tables |
| [docs/feature_dictionary.md](docs/feature_dictionary.md) | Features, formulas and the dates each one uses |
| [docs/evaluation_protocol.md](docs/evaluation_protocol.md) | Category selection and time-split rules for the two-month tables |

## Limitations

- **Old, non-local data.** The data is a 2019-2020 public store log, not data from the merchants the tool is meant for. Retrain and revalidate on a merchant's own data before relying on it.
- **No inventory, price or promotion data.** Promotion days are detected from site-wide traffic, not taken from a promotion calendar. A day counts as a promotion day when its views or purchases are well above the median of the previous 15 days, so the detection uses only earlier days. On a merchant's own upload, the detection sees only the uploaded categories.
- **Small, unstable gain.** The final model beats "same as last week" by 4.9% (seen) and 6.7% (unseen) on the test weeks, with 90% intervals that include zero, and is 32% worse in one test week. On the test weeks the 28-day weekly average beats last week by 25.5% (seen), more than the final model, and several unshrunk models score higher too; on the validation weeks the weekly average is 61% worse. Smartphones account for about half of the test error and a third of the validation error, so the pooled scores mostly reflect that one category. Rankings differ between the holiday validation weeks and the promotion-heavy test weeks.
- **Test weeks were looked at.** The idea of shrinking towards last week came partly from inspecting test weeks, and the month feature was removed after the test weeks had been scored, so the test score is not fully independent of the model choice. The typical-category selection above was tried after the test weeks had been scored and is kept only as a sensitivity analysis.
- **Five-month data depends on the product-home rule.** Up to 1.1% of a month's purchases are dropped, and 33 otherwise eligible categories are excluded for high loss.
- **Many categories have no name.** 257 of the 427 eligible categories have no category name in the raw data.
- **Duplicate events cannot be confirmed.** Duplicates are estimated from the retained fields; true duplicate raw events cannot be established.

## License

Code: MIT, see [LICENSE](LICENSE). The data belongs to REES46; check the dataset pages for license and citation terms before reuse.
