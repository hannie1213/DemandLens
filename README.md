# DemandLens

Forecast next week's purchase events for an e-commerce product category from its recent daily views, add-to-cart events and purchases.

Given the last 7 days of `views`, `cart` and `purchase` counts for a category, DemandLens predicts the total number of purchase events in the following 7 days. It also returns two simple reference forecasts: last week's purchases and the recent weekly average. One global model serves every category, including categories it was not trained on.

Purchase events are a proxy for short-term demand. They are not orders, units sold or SKU-level demand.

## Results

Data: a large multi-category online store, October 2019 to February 2020, 427 product categories. The model was selected on rolling validation weeks (December 2019 to January 2020) and scored once on February 2020.

| | Validation | Test | Categories beating "same as last week" (test) |
|---|---:|---:|---:|
| Categories used for training (299) | +1.7% | +7.2% | 83% |
| Categories never seen in training (128) | +1.2% | +7.2% | 83% |

Figures are the reduction in mean absolute error relative to "same as last week". The final model is

```
forecast = last week + 0.1 x (linear regression forecast - last week)
```

with a log-ratio target, a 7-day lookback and site-wide promotion features. On the original two-month data (test weeks 17-30 November 2019) the same model improves on last week by 4% and 3%.

Nine model families were compared: KNN, decision tree, random forest, linear regression, SVR, AdaBoost, XGBoost, LightGBM and CatBoost, each with four target types and 7-, 14- and 28-day lookbacks. Over the holiday validation weeks no unshrunk model beats "same as last week", and week-to-week results swing widely. Shrinking towards last week gives a small but consistent gain. Because the model follows large swings slowly, show its forecast next to the two reference forecasts. Details: [docs/data_processing_product_home.md](docs/data_processing_product_home.md).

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
python -m pytest tests -q                     # 101 tests
```

Forecast with the trained model (`models/final_model.joblib`, 2 KB, rebuilt by `python scripts/train_all.py`):

```python
import pandas as pd
from demandlens.models.predict import load_model

predictor = load_model("models/final_model.joblib")
history = pd.read_csv("my_category.csv")   # date, category_id, views, cart, purchase; at least the last 7 days
predictor.predict(history)
# {category_id: {"forecast", "baseline_last_week", "baseline_weekly_average",
#                "target_start_date", "target_end_date", "warnings"}}
```

The predictor checks for missing columns, gaps in the dates, too few days, and negative or non-numeric counts. It also warns when last week's purchases fall outside the training range. Readable names for the eligible categories are in `data/processed/categories_for_website.csv`.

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

To run a single configuration, call the training engine directly. It fits once, on seen categories, before the first validation origin, and returns validation and test predictions with both baselines:

```python
from demandlens.models.train import train_and_predict
run = train_and_predict({"source": "product_home", "candidate": "eligible", "lookback": 7,
                         "model": "tree", "target": "relative", "events": "input"})
run["predictions"]   # split, category_id, y, y_pred, baseline_last_week, baseline_weekly_average, held_out
```

`candidate` is `eligible`, `20` or `10`; `events` is `none`, `input` or `all`; `shrink` sets the weight towards last week. `notebooks/05_baselines_models.ipynb` uses it to compare the baselines with KNN, decision tree and random forest.

## Two-month preparation pipeline

The October-November tables, the 10- and 20-category subsets, the sliding-window feature files and the exploratory figures come from an earlier pipeline:

```powershell
python scripts/build_daily.py --dataset multi_store --months 2019-Oct 2019-Nov --project-root .
python scripts/select_categories.py                    # quality checks, 10/20-category subsets, calendar audit
python scripts/build_windows.py                        # windows for lookback 7, 14, 28
python scripts/build_features.py                       # window feature tables
python scripts/run_eda.py                              # five figures in reports/figures/
```

`build_daily.py` reads `data/raw/<dataset>/<month>.csv` or downloads it from Kaggle. Add `--no-download --keep-raw` to use local files only. It keeps view, cart and purchase events, counts the rest separately, and never fills missing category-days with zero.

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
  figures/                         exploratory figures
notebooks/                         raw inspection, aggregation, quality, EDA, windows and features, baselines and models
docs/                              data dictionary, feature dictionary, evaluation protocol, method write-ups
tests/                             aggregation, splits, leakage, product-home and model tests
```

## Documentation

| Document | Content |
|---|---|
| [docs/data_processing_product_home.md](docs/data_processing_product_home.md) | Five-month dataset, checks, model comparison and final model |
| [docs/data_dictionary.md](docs/data_dictionary.md) | Field definitions |
| [docs/feature_dictionary.md](docs/feature_dictionary.md) | Features, formulas and the dates each one uses |
| [docs/evaluation_protocol.md](docs/evaluation_protocol.md) | Category selection and time-split rules for the two-month tables |
| [docs/report_m2_dataset.md](docs/report_m2_dataset.md) | Dataset and aggregation notes |
| [docs/m3_report.md](docs/m3_report.md) | Data quality, category selection and time splitting |

## Limitations

- **Old, non-local data.** The data is a 2019-2020 public store log, not data from the merchants the tool is meant for. Retrain and revalidate on a merchant's own data before relying on it.
- **No inventory, price or promotion data.** Promotion days are detected from site-wide traffic, not taken from a promotion calendar.
- **Small gain.** The final model beats "same as last week" by about 7% on the test weeks. Rankings differ between the holiday validation weeks and the promotion-heavy test weeks.
- **Test weeks were looked at.** The idea of shrinking towards last week came partly from inspecting test weeks, so the test score is not fully independent of the model choice.
- **Five-month data depends on the product-home rule.** Up to 1.1% of a month's purchases are dropped, and 57 categories are excluded for high loss.
- **Many categories have no name.** 257 of the 427 eligible categories have no category name in the raw data.
- **Duplicate events cannot be confirmed.** Duplicates are estimated from the retained fields; true duplicate raw events cannot be established.

## License

Code: MIT, see [LICENSE](LICENSE). The data belongs to REES46; check the dataset pages for license and citation terms before reuse.
