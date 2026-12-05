# DemandLens

Forecast next week's purchase events for an e-commerce product category from its recent daily views, add-to-cart events and purchases.

Given the last 7 days of `views`, `cart` and `purchase` counts for a category, DemandLens predicts the total number of purchase events in the following 7 days. It also returns two simple reference forecasts: last week's purchases and the average week over the last four weeks. One global model serves every category, including categories it was not trained on.

Purchase events are a proxy for short-term demand. They are not orders, units sold or SKU-level demand.

## Results

Data: a large multi-category online store, October 2019 to February 2020, 427 product categories. The model was selected on rolling validation weeks (December 2019 to January 2020) and scored once on February 2020.

| | Validation | Test | Categories beating "same as last week" (test) |
|---|---:|---:|---:|
| Categories used for training (299) | +20.5% | +6.7% | 76% |
| Categories never seen in training (128) | +6.6% | +18.0% | 78% |

Figures are the reduction in mean absolute error relative to "same as last week". The final model is

```
forecast = last week + 0.4 x (linear regression forecast - last week)
```

with a relative target (next week / last week), a 7-day lookback and site-wide promotion features. The gain is unstable. Most of the validation gain comes from the week after New Year, and in the test week from 2 February the model is 89% worse than last week, almost entirely because of smartphones. On the original, unmodified two-month data (test weeks 17-30 November 2019) the same model is 9.9% worse than last week on seen categories and 4.0% worse on unseen ones.

Nine model families were compared: KNN, decision tree, random forest, linear regression, SVR, AdaBoost, XGBoost, LightGBM and CatBoost, each with four target types and 7-, 14- and 28-day lookbacks. Over the holiday validation weeks no unshrunk model beats "same as last week", and week-to-week results swing widely. Shrinking towards last week gives the best validation score, but the gain does not hold in every week or period. Show the forecast next to the two reference forecasts. Details: [docs/data_processing_product_home.md](docs/data_processing_product_home.md).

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
python -m pytest tests -q                     # 111 tests
```

Forecast with the trained model (`models/final_model.joblib`, 2 KB, rebuilt by `python scripts/train_all.py`):

```python
import pandas as pd
from demandlens.models.predict import load_model

predictor = load_model("models/final_model.joblib")
history = pd.read_csv("my_category.csv")   # date, category_id, views, cart, purchase; at least 7 days, 28 recommended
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

- the model comparison to `reports/tables/product_home/`
- tuning results to `reports/tables/e6_tuning_results.csv`
- validation and test predictions to `reports/predictions/`
- the model to `models/final_model.joblib`, with its description in `models/model_card.json`

`notebooks/05_baselines_models.ipynb` walks through the same model selection step by step: it reads the stage 1 and tuning tables, re-runs the selected configuration of every model family and checks the results against the saved tables.

`python scripts/run_eda_five_month.py` draws five exploratory figures of the 427 eligible categories over all 152 days into `reports/figures/`.

To run a single configuration, call the training engine directly. It fits once, on seen categories, before the first validation origin, and returns validation and test predictions with both baselines:

```python
from demandlens.models.train import train_and_predict
run = train_and_predict({"source": "product_home", "candidate": "eligible", "lookback": 7,
                         "model": "tree", "target": "relative", "events": "input"})
run["predictions"]   # split, category_id, y, y_pred, baseline_last_week, baseline_weekly_average, held_out
```

`candidate` is `eligible`, `20` or `10`; `events` is `none`, `input` or `all`; `shrink` sets the weight towards last week.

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
- **Unstable gain.** The final model beats "same as last week" by 6.7% (seen) and 18.0% (unseen) on the test weeks, but is 89% worse in one test week and worse on the two-month check. Smartphones account for about half of the test error and a third of the validation error, so the pooled scores mostly reflect that one category. Rankings differ between the holiday validation weeks and the promotion-heavy test weeks.
- **Test weeks were looked at.** The idea of shrinking towards last week came partly from inspecting test weeks, so the test score is not fully independent of the model choice.
- **Five-month data depends on the product-home rule.** Up to 1.1% of a month's purchases are dropped, and 33 otherwise eligible categories are excluded for high loss.
- **Many categories have no name.** 257 of the 427 eligible categories have no category name in the raw data.
- **Duplicate events cannot be confirmed.** Duplicates are estimated from the retained fields; true duplicate raw events cannot be established.

## License

Code: MIT, see [LICENSE](LICENSE). The data belongs to REES46; check the dataset pages for license and citation terms before reuse.
