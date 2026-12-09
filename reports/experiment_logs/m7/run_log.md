# M7 Execution & Module Summary: Streamlit Interface and Replenishment Reference
**Files:** `app/Home.py`, `src/demandlens/inventory/replenishment.py`, `src/demandlens/inventory/__init__.py`, `tests/test_replenishment.py`

---

## 1. Overview

In DemandLens, the forecasting pipeline outputs 7-day purchase-event predictions for product categories, while historical replay and evaluation scripts produce backtest records and test-split metrics. To make these results usable without running scripts manually from the terminal, I built a four-page Streamlit web application (`app/Home.py`), implemented a rule-based replenishment reference module (`src/demandlens/inventory/replenishment.py`), and added unit tests (`tests/test_replenishment.py`).

## 2. Streamlit Web Interface (`app/Home.py`)

The web app connects the saved model artifact (`linear`, 14-day lookback, 7-day horizon) with category data, historical replay records, and evaluation tables across four views:

- **Home**: Gives a short overview of the app workflow, shows the active model settings, and notes the scope of the dataset and replenishment reference.
- **Weekly Demand Forecast**: Lets users pick a category and check 7-day purchase-event predictions using three input modes (**Demo**, **Manual Input**, and **Upload CSV**), displays the 7-day baseline comparison and percentage change, and supports exporting the output as a CSV file.
- **Historical Replay**: Lets users choose a category and adjust a cut-off slider across past dates to compare historical 7-day forecasts against actual observed purchase events and inspect the absolute error.
- **Model Insights**: Displays the saved test-split comparison table (`baseline_A` vs. `final` across MAE, RMSE, WAPE, and relative improvements) and the `E2` ablation summary (`purchase_only` vs. `with_behavior`).

## 3. Rule-Based Replenishment Reference (`replenishment.py`)

Because the model predicts 7-day purchase events rather than exact unit order quantities, I added a rule-based replenishment module in `src/demandlens/inventory/replenishment.py` and placed it under the forecast view as **Replenishment Reference**.

Using the predicted 7-day purchase events (`forecast_events`), average units per purchase event (`units_per_event`), current stock (`stock`), incoming stock (`incoming`), lead time in days (`lead_time_days`), safety stock (`safety_stock`), and a checkbox indicating whether incoming stock arrives on time (`incoming_arrives_in_time`), the calculation works in two steps:

1. Estimate daily unit demand across a 7-day week:
   `daily_demand = (forecast_events * units_per_event) / 7`
2. When `lead_time_days <= 7`, calculate expected demand during the lead-time window plus safety stock, subtract current stock and effective incoming stock (counted only when `incoming_arrives_in_time` is true), and round up to a whole-unit recommendation with a minimum of `0`:
   `recommended_units = max(0, ceil(daily_demand * lead_time_days + safety_stock - stock - effective_incoming))`

### Parameter Rules and Edge Cases

| Input Parameter | Role in Calculation | Validation and Edge Cases |
| :--- | :--- | :--- |
| `forecast_events` | Predicted 7-day purchase events | Must be non-negative; raises `ValueError` if below 0 |
| `units_per_event` | Assumed average units per purchase event | Must be non-negative; raises `ValueError` if below 0 |
| `stock` | Current available stock | Must be non-negative; raises `ValueError` if below 0 |
| `incoming` | Pending incoming stock | Must be non-negative; raises `ValueError` if below 0 |
| `incoming_arrives_in_time` | Whether incoming stock arrives before needed | Subtracted only when checked; treated as `0.0` when unchecked |
| `lead_time_days` | Replenishment lead time in days | Must be non-negative; if above 7 days, returns no numeric order quantity and shows a warning |
| `safety_stock` | Extra buffer stock | Must be non-negative; raises `ValueError` if below 0 |

## 4. Testing and Local Verification

To verify the replenishment logic across normal inputs, conditional incoming stock, lead-time boundary conditions, and invalid negative inputs, I wrote four unit tests in `tests/test_replenishment.py` and ran `pytest` (`PYTHONPATH=src`). All four tests passed (`4 passed`), and all four Streamlit views loaded and updated locally at `http://localhost:8501` on Windows.

| Test Function | Scenario Tested | Expected Behavior | Status |
| :--- | :--- | :--- | :--- |
| `test_recommend_basic` | Standard inputs, incoming stock not arriving in time | Computes ceiling of lead-time demand + safety stock - current stock | Passed |
| `test_recommend_incoming_in_time` | Incoming stock arrives before needed | Subtracts incoming stock from recommended order units | Passed |
| `test_recommend_lead_time_over_7` | Lead time greater than 7 days (`lead_time_days = 10`) | Returns `recommended_units = None` with a warning message | Passed |
| `test_recommend_negative_raises` | Negative stock value (`stock = -1`) | Raises `ValueError` | Passed |

## 5. Limitations and Assumptions

- **Dataset and Scope**: The underlying model is trained on 2019–2020 public e-commerce event logs and predicts 7-day purchase events rather than live store inventory or exact unit sales.
- **Rule-Based Assumptions**: The replenishment calculator is a simple rule-based reference rather than a full inventory optimization model; it assumes uniform daily demand across the 7-day horizon, relies on user-entered assumptions (units per event, safety stock, and arrival timing), and disables numeric recommendations when lead time exceeds 7 days.

---

## Appendix: Individual Contribution — Shynar

For DemandLens, I implemented the four-page Streamlit interface (`app/Home.py`), the rule-based replenishment helper (`src/demandlens/inventory/replenishment.py` and `src/demandlens/inventory/__init__.py`), and the unit test suite (`tests/test_replenishment.py`).

Specifically, I built the `Home`, `Weekly Demand Forecast`, `Historical Replay`, and `Model Insights` views so users can inspect forecasts, compare past predictions against actual events, view saved model evaluation tables, and check replenishment estimates in one place. I also added input validation and horizon checks (`lead_time_days <= 7`), verified all four unit tests with `pytest`, and resolved local Windows setup issues including `PYTHONPATH=src` module discovery, test file naming, and local firewall permission for Streamlit.
