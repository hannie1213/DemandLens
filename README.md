# DemandLens

DemandLens forecasts how many purchases a product category of an online store will get next week.

You give it the last two weeks of daily counts for a category: how often its products were viewed, added to a cart and bought. It returns a forecast for the next seven days, together with two simple reference forecasts: "same as last week" and "the average of the last four weeks". One model serves every category, including categories it has never seen.

Purchases here are purchase events in the store's log, used as a rough measure of short-term demand. They are not orders or units sold.

## What we found

We used five months of public data from a large online store (October 2019 to February 2020, a few hundred product categories). The models were tuned on December and January and tested on February.

- **"Same as last week" is hard to beat.** We compared nine kinds of models, from nearest neighbours and decision trees to gradient boosting. Over the December–January holidays none of them beat simply repeating last week's number.
- **Which method wins depends on the period.** In February several models beat last week, but so did a plain four-week average. Methods that win in one period lose in the other, as the figure below shows.
- **The final model stays close to last week.** It starts from last week's purchases and moves a fifth of the way towards a linear regression forecast. On average it is a few percent more accurate than "same as last week", in both periods and on categories it has never seen, but not in every week.
- **So it is shown next to the simple forecasts.** The tool always returns the two reference forecasts alongside its own.

![Weekly error of three forecasts relative to "same as last week"](reports/figures/weekly_regime.png)

Bars above 1× have more error than "same as last week"; bars below have less.

The full numbers, the model comparison and how the final model was chosen are in [docs/data_processing_product_home.md](docs/data_processing_product_home.md) and [docs/evaluation_protocol.md](docs/evaluation_protocol.md).

## Data

The data is the REES46 event log of a multi-category online store: every product view, add-to-cart and purchase. October and November 2019 are on [Kaggle](https://www.kaggle.com/datasets/mkechinov/ecommerce-behavior-data-from-multi-category-store); later months are only on the REES46 open-data site. We count the events per category and day. A second dataset, a [cosmetics shop](https://www.kaggle.com/datasets/mkechinov/ecommerce-events-history-in-cosmetics-shop), is prepared for comparison.

In December 2019 the store renumbered its categories, so a category cannot be followed across that month by its ID. We follow products instead: every product stays in the category it belonged to in October and November. A product that first appears later joins a category only when it is clear where it belongs; the rest are dropped, which loses about 1% of purchases at most.

We keep the categories that have data on every day, enough purchases and little loss from this step. About a third of them are held out from training, to check how the model does on categories it has never seen.

## Quick start

Requires Python 3.11 or newer.

```powershell
python -m pip install -r requirements.txt
$env:PYTHONPATH = (Join-Path $PWD 'src')      # bash: export PYTHONPATH="$PWD/src"
python -m pytest tests -q
```

Make a forecast with the trained model:

```python
import pandas as pd
from demandlens.models.predict import load_model

predictor = load_model("models/final_model.joblib")
history = pd.read_csv("my_category.csv")   # date, category_id, views, cart, purchase; at least 14 days
predictor.predict(history)
# per category: the forecast, the two reference forecasts, the forecast week and any warnings
```

The predictor checks the input (missing columns, gaps in the dates, too few days, negative counts) and adds a warning when something looks unusual. Promotion days are detected from the uploaded data, or can be passed with `promo_days=[...]`. Readable category names are in `data/processed/categories_for_website.csv`.

## Rebuild the data and the model

This downloads about 12 GB of raw data into `data/raw/` (not committed) and then takes about an hour.

```powershell
python scripts/build_product_home.py download     # raw monthly files
python scripts/build_product_home.py aggregate --jobs 3
python scripts/build_product_home.py build        # daily table, category names, train/held-out split
python scripts/train_all.py                       # model comparison and final model
```

`scripts/run_experiments.py` runs the experiments behind the report tables, and `scripts/export_figures.py` draws the figures. `notebooks/05_baselines_models.ipynb` walks through the model selection step by step.

An earlier version of the project used only October and November 2019. Its pipeline (`build_daily.py`, `select_categories.py`, `build_windows.py`, `build_features.py`, `run_eda.py` in `scripts/`) and notebooks 01–04 are kept for reference.

## Project structure

```
config/          dataset, split and modelling settings
data/processed/  daily tables, category names, feature tables
src/demandlens/  data preparation, features, models, evaluation
scripts/         pipeline entry points
models/          the trained model and its description (model_card.json)
reports/         result tables, predictions, figures, experiment logs
notebooks/       step-by-step walkthroughs, from raw data to models
docs/            method write-ups and dictionaries
tests/           automated checks
```

## Documentation

| Document | Content |
|---|---|
| [docs/data_processing_product_home.md](docs/data_processing_product_home.md) | How the five-month data is built, the model comparison and the final model |
| [docs/evaluation_protocol.md](docs/evaluation_protocol.md) | How models are evaluated, current results and the change log |
| [docs/data_dictionary.md](docs/data_dictionary.md) | What each column of the data tables means |
| [docs/feature_dictionary.md](docs/feature_dictionary.md) | What each model input means and which days it uses |

## Limitations

- **Old public data.** The data comes from one store in 2019–2020. Retrain and check the model on your own data before relying on it.
- **No prices, stock or promotion calendar.** Promotion days are guessed from unusually high traffic across the whole site.
- **A small, uneven gain.** The model is only slightly better than "same as last week" on average and worse in some weeks. One category, smartphones, accounts for a large share of all errors, so the overall scores mostly reflect it.
- **The test period was looked at.** Some choices were made after seeing test results, for example removing a "month" input that had inflated earlier results, so the test score is not a fully independent check.
- **Imperfect categories.** A small share of new products cannot be placed and is dropped, and many categories have no name in the raw data; they are labelled by their top brands.

## License

Code: MIT, see [LICENSE](LICENSE). The data belongs to REES46; check the dataset pages for its license and citation terms before reuse.
