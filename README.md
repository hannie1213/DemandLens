# DemandLens

**Next-week demand forecasts for every product category in your online store.**

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

DemandLens turns the traffic your store already records (product views, add-to-carts and purchases) into a forecast of next week's purchases for each category. One pre-trained model covers the whole catalogue, including categories it has never seen, and every forecast comes with two simple benchmarks, so you can tell at a glance how far to trust it.

## Why DemandLens

- **Uses data you already have.** Daily views, add-to-carts and purchases per category. No prices, stock levels or promotion plans needed.
- **One model for the whole catalogue.** New categories get a forecast as soon as they have two weeks of history.
- **Benchmarks built in.** Every forecast is returned next to "same as last week" and "average of the last four weeks".
- **Cautious by design.** The model adjusts last week's level instead of guessing from scratch, so its forecasts stay close to recent sales.
- **Promotion-aware.** Detects site-wide promotion days from your traffic, or takes your own promotion calendar.
- **Checks its input.** Rejects malformed data and flags unusual cases instead of failing silently.

## How it works

1. You provide at least the last 14 days of counts for each category.
2. DemandLens summarises recent activity: purchases, views, add-to-carts, conversion and promotion days.
3. A regression model estimates how next week will differ from last week, and the forecast moves a fifth of the way from last week's purchases towards that estimate.

## Quick start

```powershell
python -m pip install -r requirements.txt
$env:PYTHONPATH = (Join-Path $PWD 'src')      # bash: export PYTHONPATH="$PWD/src"
```

```python
import pandas as pd
from demandlens.models.predict import load_model

model = load_model("models/final_model.joblib")
history = pd.read_csv("daily_counts.csv")          # see "Input" below
forecasts = model.predict(history)                 # optional: promo_days=["2020-05-20", ...]

for category, result in forecasts.items():
    print(category, result["forecast"], result["baseline_last_week"], result["warnings"])
```

### With a promotion calendar

`models/production_model.joblib` also uses the promotion days of the coming week, which the merchant supplies in advance. In a normal week the forecast moves a fifth of the way from last week's purchases towards the model's estimate; in a week with at least three promotion days, or the week right after one, it moves halfway. Pass every promotion day, past and planned, as `promo_days`; without it each forecast carries a `promo_calendar_missing` warning.

```python
from demandlens.models.predict import check_fallback, load_model

model = load_model("models/production_model.joblib", "models/production_model_card.json")
check = check_fallback(past_results, model.card)
forecasts = model.predict(history, promo_days=calendar, fallback=check["fallback"])
```

`check_fallback` looks at normal weeks only. When the model's error over the last four normal weeks is more than 1.1 times that of last week's purchases, normal weeks fall back to last week's purchases until the model is retrained; promotion weeks keep the calendar model. `past_results` needs the columns `target_start_date`, `week_type`, `actual`, `baseline_last_week` and `model_forecast` (or `forecast`) from earlier runs. `scripts/experiments/product_home/run_production.py` retrains this model and writes its 11-week backtest to `reports/tables/product_home/production_backtest.csv`.

### Input

One row per category and day:

| Column | Meaning |
|---|---|
| `date` | Day, e.g. `2020-02-29` |
| `category_id` | Your category identifier |
| `views` | Product views that day |
| `cart` | Add-to-cart events that day |
| `purchase` | Purchase events that day |

Each category needs at least 14 consecutive days; 28 are recommended, so that the four-week benchmark can be computed. Counts must be non-negative numbers. Missing columns, invalid dates, duplicate rows, a gap in the last 14 days or too short a history raise a clear error.

### Output

For each category:

| Field | Meaning |
|---|---|
| `forecast` | Forecast purchases for the next 7 days |
| `baseline_last_week` | Benchmark: purchases in the last 7 days |
| `baseline_weekly_average` | Benchmark: average weekly purchases over up to the last four weeks (empty with less than two weeks of history) |
| `target_start_date`, `target_end_date` | The week being forecast |
| `warnings` | Cases worth a second look: no purchases last week, a weekly volume outside the range the model was trained on, or promotion days that could not be checked |

## Accuracy

DemandLens was built and tested on five months of public data from a large multi-category online store (October 2019 to February 2020). On average it is a few percent more accurate than "same as last week", including on categories it was never trained on. The gain is small and varies from week to week: in some weeks the benchmark does better, and over the December–January holidays it was hard to beat at all. That is why the benchmarks are always shown alongside the forecast.

The full evaluation is in [docs/evaluation_protocol.md](docs/evaluation_protocol.md) and [docs/data_processing_product_home.md](docs/data_processing_product_home.md).

## Good fit / not a good fit

**Good fit:** weekly planning signals across many categories at once, and a conservative reference forecast that stays close to recent sales.

**Not a good fit:** forecasts for single products, units, orders or revenue; horizons beyond the next seven days; decisions that rest on one number without looking at the benchmarks.

## Limitations

- **Trained on public data.** The model learned from one store's 2019–2020 data. Validate it on your own history before relying on it.
- **Small, uneven gain.** It improves on "same as last week" only slightly, and not in every week.
- **No business context.** It does not know prices, stock or planned campaigns; promotions are inferred from traffic unless you pass them in.
- **Purchase events, not sales.** The forecast counts purchase events in the event log, a rough measure of demand rather than orders or units sold.

## For developers

Reproduce the data and the model from the public dataset. The first step downloads about 12 GB into `data/raw/` (not committed); the rest takes about an hour.

```powershell
python scripts/build_product_home.py download
python scripts/build_product_home.py aggregate --jobs 3
python scripts/build_product_home.py build
python scripts/train_all.py
python -m pytest tests -q
```

`scripts/run_experiments.py` runs the experiments behind the evaluation, `scripts/export_figures.py` draws the report figures, and `notebooks/05_baselines_models.ipynb` walks through the model selection step by step. An earlier two-month version of the pipeline (`build_daily.py`, `select_categories.py`, `build_windows.py`, `build_features.py`, `run_eda.py`) and notebooks 01–04 are kept for reference.

```
config/          dataset, split and modelling settings
data/processed/  daily tables, category names, feature tables
src/demandlens/  data preparation, features, models, evaluation
scripts/         pipeline entry points
models/          the report's final model (model_card.json) and the production model (production_model_card.json)
reports/         result tables, predictions, figures, experiment logs
notebooks/       step-by-step walkthroughs, from raw data to models
docs/            method write-ups and dictionaries
tests/           automated checks
```

| Document | Content |
|---|---|
| [docs/data_processing_product_home.md](docs/data_processing_product_home.md) | How the training data is built, the model comparison and the final model |
| [docs/evaluation_protocol.md](docs/evaluation_protocol.md) | How the model is evaluated, current results and the change log |
| [docs/data_dictionary.md](docs/data_dictionary.md) | What each column of the data tables means |
| [docs/feature_dictionary.md](docs/feature_dictionary.md) | What each model input means and which days it uses |

## Data source and license

The model is trained on the REES46 eCommerce behaviour data: October and November 2019 on [Kaggle](https://www.kaggle.com/datasets/mkechinov/ecommerce-behavior-data-from-multi-category-store), later months on the REES46 open-data site. The data belongs to REES46; check their terms before reuse.

Code: MIT, see [LICENSE](LICENSE).
