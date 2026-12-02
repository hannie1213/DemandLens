from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from demandlens.evaluation.metrics import improvement_vs_baseline, mae, per_category_errors, rmse, wape
from demandlens.features.build_features import build_features, feature_columns
from demandlens.features.windows import make_windows
from demandlens.models.baselines import last_week, weekly_average
from demandlens.models.predict import load_model, save_model
from demandlens.models.registry import MODEL_NAMES, RelativeTargetRegressor, get_model
from demandlens.models.train import load_project_config, train_and_predict


def _daily(n_days=40, categories=("1", "2")):
    start = date(2019, 10, 1)
    rows = []
    for k, cid in enumerate(categories):
        for i in range(n_days):
            rows.append({
                "date": (start + timedelta(days=i)).isoformat(), "category_id": cid,
                "category_code": "", "views": 100 * (k + 1) + i, "cart": 10 + i,
                "purchase": (k + 1) * (i % 7 + 1),
            })
    return rows


def test_last_week_matches_feature():
    daily = _daily()
    windows, _ = make_windows(daily, 14, 7, 1)
    rows = build_features(windows, {"daily_rows": daily})
    assert np.array_equal(last_week(windows, daily), [r["purchase_last7_total"] for r in rows])


def test_weekly_average_uses_complete_weeks():
    daily = _daily()
    for lookback in (7, 14, 28):
        windows, _ = make_windows(daily, lookback, 7, 1)
        avg = weekly_average(windows, daily)
        if lookback == 7:
            assert np.array_equal(avg, last_week(windows, daily))
        w = windows[0]
        end = date.fromisoformat(w["input_end_date"])
        start = end - timedelta(days=lookback - 1)
        total = sum(r["purchase"] for r in daily if r["category_id"] == w["category_id"] and start.isoformat() <= r["date"] <= end.isoformat())
        assert avg[0] == pytest.approx(total / (lookback // 7))


def test_baselines_never_read_target_days():
    daily = _daily()
    windows, _ = make_windows(daily, 14, 7, 1)
    changed = [dict(r, purchase=10 ** 6) if r["date"] > windows[0]["input_end_date"] else r for r in daily]
    assert last_week(windows[:1], daily)[0] == last_week(windows[:1], changed)[0]
    assert weekly_average(windows[:1], daily)[0] == weekly_average(windows[:1], changed)[0]


@pytest.mark.parametrize("name", MODEL_NAMES)
@pytest.mark.parametrize("target", ["raw", "relative"])
def test_registry_models_fit_and_predict(name, target):
    daily = _daily()
    windows, _ = make_windows(daily, 14, 7, 1)
    cfg = {"daily_rows": daily, "category_ids": ["1", "2"]}
    rows = build_features(windows, cfg)
    cols = feature_columns(cfg)
    x = pd.DataFrame([{c: float(r[c]) for c in cols} for r in rows], columns=cols)
    y = np.asarray([float(r["y"]) for r in rows])
    model = get_model(name, None, cols, target)
    if target == "relative":
        assert isinstance(model, RelativeTargetRegressor)
    model.fit(x, y)
    assert model.predict(x).shape == y.shape


def test_unknown_model_and_target_rejected():
    with pytest.raises(ValueError):
        get_model("svm")
    with pytest.raises(ValueError):
        get_model("rf", target="log")


def test_metrics():
    y, p, b = [10, 0, 30], [12, 0, 24], [20, 0, 20]
    assert mae(y, p) == pytest.approx(8 / 3)
    assert rmse(y, p) == pytest.approx(np.sqrt(40 / 3))
    assert wape(y, p) == pytest.approx(0.2)
    assert improvement_vs_baseline(y, p, b) == pytest.approx(1 - (8 / 3) / (20 / 3))
    assert np.isnan(wape([0, 0], [1, 1]))
    assert np.isnan(improvement_vs_baseline([1], [2], [1]))
    df = pd.DataFrame({"category_id": ["a", "a", "b"], "y": y, "y_pred": p, "baseline_last_week": b, "baseline_weekly_average": b})
    assert list(per_category_errors(df)["category_id"]) == ["a", "b"]


@pytest.fixture(scope="module")
def project():
    return load_project_config()


def test_train_uses_only_training_windows(project):
    run = train_and_predict({"project": project, "candidate": "10", "lookback": 7, "model": "tree"})
    assert run["n_train"] == 170
    data = run["data"]
    first_val = project["m3"]["sources"]["multi_store"]["split"]["val_origin_start"]
    assert all(data["rows"][i]["target_end_date"] < first_val for i in data["parts"]["train"])
    pred = run["predictions"]
    assert set(pred["split"]) == {"validation", "test"}
    assert {"y_pred", "baseline_last_week", "baseline_weekly_average"} <= set(pred.columns)
    assert (pred["y_pred"] >= 0).all()


def test_lookback_28_has_no_training_windows(project):
    with pytest.raises(ValueError, match="No training windows"):
        train_and_predict({"project": project, "candidate": "10", "lookback": 28, "model": "knn"})


def test_predictor_matches_training_engine(project, tmp_path):
    run = train_and_predict({"project": project, "candidate": "20", "lookback": 14, "model": "rf", "target": "relative"})
    data = run["data"]
    card = {
        "lookback_days": 14, "horizon_days": 7, "features": data["feature_cols"],
        "training_categories": data["feature_config"]["category_ids"],
        "holidays": data["feature_config"]["holidays"], "use_behavior": True, "use_category": True,
        "training_range": {"purchase_last7_total": [0, 1e9]},
    }
    save_model(run["model"], card, tmp_path / "final_model.joblib")
    predictor = load_model(tmp_path / "final_model.joblib")
    daily = pd.DataFrame(data["daily"])
    row = run["predictions"][run["predictions"]["split"] == "validation"].iloc[0]
    hist = daily[(daily["category_id"] == row["category_id"]) & (daily["date"] <= row["input_end_date"])]
    out = predictor.predict(hist[["date", "category_id", "views", "cart", "purchase"]])
    got = out[str(row["category_id"])]
    assert got["forecast"] == pytest.approx(row["y_pred"])
    assert got["baseline_last_week"] == pytest.approx(row["baseline_last_week"])
    assert got["baseline_weekly_average"] == pytest.approx(row["baseline_weekly_average"])
    assert got["target_start_date"] == row["target_start_date"]
    with pytest.raises(ValueError, match="required"):
        predictor.predict(hist.tail(5))
    with pytest.raises(ValueError, match="continuous"):
        predictor.predict(hist.drop(hist.index[-3]))
    unknown = hist.assign(category_id="999")
    assert "category_not_in_training_set" in predictor.predict(unknown)["999"]["warnings"]


def test_predictor_adds_promotion_features(tmp_path):
    from demandlens.features.events import add_event_features

    daily = _daily(n_days=40)
    events = {"promo_days": ["2019-10-10", "2019-10-25"]}
    windows, _ = make_windows(daily, 14, 7, 1)
    cfg = {"daily_rows": daily, "category_ids": []}
    rows = add_event_features(build_features(windows, cfg, True, False), events)
    cols = feature_columns(cfg, True, False) + ["ev_input_promo_days_last7", "ev_input_promo_days_prev7"]
    x = pd.DataFrame([{c: float(r[c]) for c in cols} for r in rows], columns=cols)
    model = get_model("linear", None, cols, "raw").fit(x, [float(r["y"]) for r in rows])
    card = {
        "lookback_days": 14, "horizon_days": 7, "features": cols, "training_categories": [],
        "holidays": [], "use_behavior": True, "use_category": False, "events": events,
        "training_range": {"purchase_last7_total": [0, 1e9]},
    }
    save_model(model, card, tmp_path / "final_model.joblib")
    predictor = load_model(tmp_path / "final_model.joblib")
    w = next(i for i, r in enumerate(rows) if r["ev_input_promo_days_last7"] > 0)
    hist = pd.DataFrame(daily)
    hist = hist[(hist.category_id == rows[w]["category_id"]) & (hist.date <= rows[w]["input_end_date"])]
    got = predictor.predict(hist[["date", "category_id", "views", "cart", "purchase"]])[rows[w]["category_id"]]
    assert got["forecast"] == pytest.approx(max(float(model.predict(x.iloc[[w]])[0]), 0.0))


def test_product_home_engine_trains_on_seen_categories_only():
    run = train_and_predict({
        "source": "product_home", "candidate": "10", "lookback": 7, "model": "linear",
        "target": "logratio", "events": "input", "shrink": 0.1,
    })
    data, pred = run["data"], run["predictions"]
    assert run["n_train"] > 0
    assert {data["rows"][i]["category_id"] for i in data["parts"]["train"]} <= set(data["train_categories"])
    first_val = data["split"]["val_origin_start"]
    assert all(data["rows"][i]["target_end_date"] < first_val for i in data["parts"]["train"])
    assert "ev_input_promo_days_last7" in data["feature_cols"]
    assert not any(c.startswith("cat_is_") for c in data["feature_cols"])
    assert set(pred["split"]) == {"validation", "test"}
    assert pred["input_end_date"][pred["split"] == "test"].min() == data["split"]["test_origin_start"]
    assert (pred["y_pred"] >= 0).all() and "held_out" in pred.columns


def test_product_home_rejects_unknown_candidate():
    with pytest.raises(ValueError, match="candidate"):
        train_and_predict({"source": "product_home", "candidate": "5", "lookback": 7, "model": "tree"})
