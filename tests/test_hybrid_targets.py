import numpy as np
import pandas as pd

from demandlens.models.registry import SCALE_COLUMN, DeltaTargetRegressor, LogRatioTargetRegressor, ShrinkToLastWeekRegressor, get_model
from sklearn.dummy import DummyRegressor


def _frame(n=60, seed=0):
    rng = np.random.default_rng(seed)
    last7 = rng.integers(0, 200, n).astype(float)
    X = pd.DataFrame({SCALE_COLUMN: last7, "views_last7_total": last7 * 30, "cart_trend": rng.normal(size=n)})
    return X, last7


def test_delta_with_zero_adjustment_equals_last_week():
    X, last7 = _frame()
    est = DeltaTargetRegressor(DummyRegressor(strategy="constant", constant=0.0)).fit(X, last7 + 5)
    assert np.allclose(est.predict(X), last7)


def test_delta_learns_constant_shift():
    X, last7 = _frame()
    est = DeltaTargetRegressor(DummyRegressor()).fit(X, last7 + 5)
    assert np.allclose(est.predict(X), last7 + 5)


def test_logratio_recovers_proportional_target():
    X, last7 = _frame()
    y = np.expm1(np.log1p(last7) + np.log(1.5))
    est = LogRatioTargetRegressor(DummyRegressor()).fit(X, y)
    assert np.allclose(est.predict(X), y)


def test_boosting_models_with_hybrid_targets():
    X, last7 = _frame(120)
    y = last7 * 1.1 + 3
    for name in ("xgb", "lgbm", "cat", "ada", "svr", "linear"):
        for target in ("delta", "logratio"):
            pred = get_model(name, None, list(X.columns), target, 0).fit(X, y).predict(X)
            assert pred.shape == (len(X),) and np.isfinite(pred).all()


def test_shrink_moves_fraction_of_the_way_from_last_week():
    X, last7 = _frame()
    full = get_model("linear", None, list(X.columns), "logratio", 0).fit(X, last7 * 1.2).predict(X)
    est = get_model("linear", None, list(X.columns), "logratio", 0, shrink=0.2)
    assert isinstance(est, ShrinkToLastWeekRegressor)
    assert np.allclose(est.fit(X, last7 * 1.2).predict(X), last7 + 0.2 * (np.clip(full, 0, None) - last7))
    zero = get_model("linear", None, list(X.columns), "logratio", 0, shrink=0.0).fit(X, last7 * 1.2)
    assert np.allclose(zero.predict(X), last7)


def test_shrink_clips_a_negative_inner_forecast_before_shrinking():
    X, last7 = _frame()
    est = ShrinkToLastWeekRegressor(DummyRegressor(strategy="constant", constant=-50.0), 0.4).fit(X, last7)
    assert np.allclose(est.predict(X), 0.6 * last7)
