# EDA, windows and features execution log

Execution date: 4 December 2026. Owner: M4. Input: M3 `data/processed/daily_category.csv` (10 selected categories, 61 calendar days, 2019-10-01..2019-11-30). Development window for EDA is 2019-10-01..2019-10-31 (310 rows = 10 categories × 31 days). All code is English; the standalone scripts and notebooks are runnable end to end.

Resource note (whole pipeline): the dataset is small — 610 daily rows expand to at most 1,160 windows (480 + 410 + 270), each with 28 features. Everything runs in memory over a list of dicts; peak memory is under ~10 MB and every step completes sub-second. The only separately timed step is the leakage test suite (0.027 s). Per-step wall-clock/memory was not otherwise instrumented, so no fabricated timings are reported here.

## Step 1 — EDA (5 figures + zero-purchase verification)

| Figure | Finding |
|---|---|
| `eda_category_concentration.png` | Purchases are highly concentrated: top-1 category (smartphone) = 72.4% of dev-period purchases, cumulative top-3 = 88.4% (of the 10 selected categories). |
| `eda_zero_purchase.png` | Zero-purchase days are rare and localized: keds shows 16.1% (5/31 days), the other 9 categories 0%. |
| `eda_weekday.png` | Weak weekday effect: Friday peak / Tuesday trough, about a 1.1× spread (raw 1.12×; 1.08× after excluding the 2019-10-04 Friday spike). |
| `eda_trend.png` | Purchase volume rises to a mid-month peak then declines; first and last weeks are nearly equal (the +4.3% half-vs-half change is sensitive to the split point). |
| `eda_funnel.png` | Event-count ratios (not unique-user conversion): cart/view 4.2%, purchase/cart 67.1%, purchase/view 2.8%; log y-axis. |

Zero-purchase verification: every category is dense (`rows=31/31`, `missing_rows=0`). keds `mean_daily_purchase=1.7`; Poisson-expected zero share `P(0)=e^(-1.7)≈18.7%`, consistent with the observed 16.1% (5/31). Each of the 5 zero days has positive views (324–482) and normal platform daily totals (12,120–16,237), so they are real zero purchases, not collection gaps. Verified in `notebooks/03_eda.ipynb` (executed, 12 cells) and mirrored in `scripts/run_eda.py` via `check_zero_purchase()`.

## Step 2 — Window construction (`make_windows`)

Implementation: `src/demandlens/features/windows.py` (`make_windows(daily_df, lookback, horizon, step) -> (windows, meta)`, `detect_missing_dates`, `WINDOW_FIELDS`) + batch export `scripts/build_windows.py`. Params read from `config/config.yaml` `task:` section (`lookback_days: [7,14,28]`, `horizon_days: 7`, `step_days: 1`), not hardcoded.

| Lookback | Windows | Train / Val / Test (per category) |
|---:|---:|---:|
| 7 | 480 | 17 / 1 / 2 |
| 14 | 410 | 10 / 1 / 2 |
| 28 | 270 | 0 / 1 / 2 |

Leakage guarantee: `target_start_date == input_end_date + 1 day`; each window is grouped per `category_id` (no cross-category stitching); a window whose `[input_start, target_end]` span touches a collection-gap day is excluded, never zero-filled. The primary table is gap-free (610/610 observed), so gap exclusion is a no-op here but keeps the T4 contract.

## Step 3 — Feature engineering (`build_features`)

Implementation: `src/demandlens/features/build_features.py` + batch export `scripts/build_features.py`. Output: `data/processed/windows_lookback{7,14,28}.csv` with 28 features.

| Group | Count | Features |
|---|---|---|
| Purchase | 5 | `purchase_last7_total`, `purchase_prev7_total`, `purchase_last14_total`, `purchase_last7_avg`, `purchase_trend` |
| Views/cart | 9 | `views_last7_total`, `views_prev7_total`, `views_trend`, `cart_last7_total`, `cart_prev7_total`, `cart_trend`, `cart_view_ratio`, `purchase_cart_ratio`, `purchase_wow_ratio` |
| Calendar | 4 | `cal_target_weekday`, `cal_target_month`, `cal_target_cross_month`, `cal_target_holiday` |
| Category identity | 10 | `cat_is_<id>` one-hot |

Two ablation switches for M6: `use_behavior=False` keeps purchase+calendar only; `use_category=False` drops the 10 one-hot features. Calendar holidays are Malaysian federal dates in range (`2019-10-27` Deepavali, `2019-11-09` Maulidur Rasul) — public/known-ahead, no promo data.

## Step 4 — Leakage audit

- `tests/test_windows_leakage.py`: 13 tests (8 window + 5 feature) — all pass (0.027 s). Covers target-after-input, per-category contiguity, y-sums-only-target, gap exclusion, step stride, window-count formula, invalid-params, feature target-invariance, input-window-only, use_behavior/use_category isolation, and denominator-zero safety.
- `docs/feature_dictionary.md`: per-feature name / meaning / formula / relative date range (e.g. `t-6..t`), as the human-auditable leakage reference.
- `notebooks/04_features_windows.ipynb`: end-to-end make_windows → build_features with leakage assertions.

## Executed commands

- `python scripts/run_eda.py` → 5 PNGs written to `reports/figures/`, zero-purchase diagnostic printed (real zeros).
- `python scripts/build_windows.py` → 480/410/270 windows written to `data/processed/`.
- `python scripts/build_features.py` → 3 feature CSVs written (window columns + 28 features + `y`).
- `python tests/test_windows_leakage.py -v` → 13 tests OK (0.027 s).
- Notebooks `03_eda.ipynb`, `04_features_windows.ipynb` executed end to end (all cells, no errors).

## Problems encountered

| Problem | Root cause | Resolution |
|---|---|---|
| EDA ran without pandas | System Python (`C:\Python314`, 3.14.6) has matplotlib+numpy but no pandas/yaml | Used stdlib `csv` + numpy + matplotlib; config loaded with a yaml-or-regex fallback |
| Bundled Python lacks PyYAML | 3.12.14 runtime has pandas/numpy, no yaml/nbformat | `build_windows.py` / `build_features.py` use a regex-only config reader |
| Chinese labels in figures | Default font lacked CJK glyphs | Registered SimHei; later all code/output converted to English (repo is now all-English) |
| Denominator-zero noise | `prev7==0` made trend/wow degrade to raw totals (scale distortion for KNN/trees) | Neutral fallbacks: trend→0.0, wow→1.0, conversion→0.0 |
| 28-day lookback has 0 train samples | 61-day primary history: 28 input + 7 target = 35 days > 31-day dev period | Data-quantity limitation, not code. 27 windows still generated; training decision deferred to M5/M6 with more data |

## Remaining items

Final category count (10 vs 20) is chosen later by validation. The 28-day zero-train limitation requires a data/scope decision before any 28-day training run. EDA/feature report text, the PPT page and the M7 chart component are written separately from this execution log.

## Note of 6 December 2026

`cal_target_month` was removed from `build_features.py` (see the change log in `docs/evaluation_protocol.md`). `python scripts/build_features.py` was run again: `data/processed/windows_lookback{7,14,28}.csv` now carry 27 features instead of the 28 recorded above; the same rows, and every other column unchanged.
