from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from demandlens.evaluation.metrics import improvement_vs_baseline, mae, per_category_errors, rmse, wape
from demandlens.features.build_features import build_features, feature_columns
from demandlens.features.events import add_event_features
from demandlens.features.windows import make_windows
from demandlens.models.baselines import last_week, weekly_average
from demandlens.models.predict import check_fallback, load_model, save_model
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
    ref = hist.sort_values("date").tail(28)
    assert got["baseline_weekly_average"] == pytest.approx(float(ref["purchase"].astype(int).sum()) / (len(ref) // 7))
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
    got = predictor.predict(hist[["date", "category_id", "views", "cart", "purchase"]], promo_days=events["promo_days"])[rows[w]["category_id"]]
    assert got["forecast"] == pytest.approx(max(float(model.predict(x.iloc[[w]])[0]), 0.0))


def _promo_predictor(tmp_path, card_extra=None):
    daily = _daily(n_days=60)
    windows, _ = make_windows(daily, 7, 7, 1)
    cfg = {"daily_rows": daily, "category_ids": []}
    rows = build_features(windows, cfg, True, False)
    cols = feature_columns(cfg, True, False) + ["ev_input_promo_days_last7"]
    rows = add_event_features(rows, {"promo_days": []})
    for i, r in enumerate(rows):
        r["ev_input_promo_days_last7"] = i % 3
    x = pd.DataFrame([{c: float(r[c]) for c in cols} for r in rows], columns=cols)
    y = [float(r["y"]) + 50 * r["ev_input_promo_days_last7"] for r in rows]
    model = get_model("linear", None, cols, "raw").fit(x, y)
    card = {
        "lookback_days": 7, "horizon_days": 7, "features": cols, "training_categories": [],
        "holidays": [], "use_behavior": True, "use_category": False,
        "events": {"promo_days": ["2019-10-05"]},
        "training_period": {"input_start": "2019-10-01", "target_end": "2019-10-31"},
        "training_range": {"purchase_last7_total": [0, 1e9]},
        **(card_extra or {}),
    }
    save_model(model, card, tmp_path / "final_model.joblib")
    return load_model(tmp_path / "final_model.joblib")


def _history(start, n_days, spike=None):
    rows = []
    for i in range(n_days):
        d = date.fromisoformat(start) + timedelta(days=i)
        views, purchase = 1000, 20 + i % 7
        if spike is not None and d.isoformat() == spike:
            views, purchase = 3000, 80
        rows.append({"date": d.isoformat(), "category_id": "1", "views": views, "cart": 50, "purchase": purchase})
    return pd.DataFrame(rows)


def test_predictor_promo_days_argument_changes_forecast(tmp_path):
    predictor = _promo_predictor(tmp_path)
    hist = _history("2020-05-01", 21)
    plain = predictor.predict(hist, promo_days=[])["1"]["forecast"]
    promo = predictor.predict(hist, promo_days=["2020-05-20", "2020-05-21"])["1"]["forecast"]
    assert promo == pytest.approx(plain + 100, rel=1e-6)


def test_predictor_detects_promo_days_from_upload(tmp_path):
    predictor = _promo_predictor(tmp_path)
    flat = predictor.predict(_history("2020-05-01", 21))["1"]
    spiked = predictor.predict(_history("2020-05-01", 21, spike="2020-05-19"))["1"]
    assert spiked["forecast"] > flat["forecast"]
    assert "promo_days_unknown" not in flat["warnings"]


def test_predictor_warns_when_promo_days_cannot_be_detected(tmp_path):
    predictor = _promo_predictor(tmp_path)
    got = predictor.predict(_history("2020-05-01", 7))["1"]
    assert "promo_days_unknown" in got["warnings"]
    assert "promo_days_unknown" not in predictor.predict(_history("2020-05-01", 7), promo_days=[])["1"]["warnings"]


def test_predictor_uses_card_promo_days_inside_training_period(tmp_path):
    predictor = _promo_predictor(tmp_path)
    hist = _history("2019-10-01", 7)
    got = predictor.predict(hist)["1"]
    assert got["forecast"] == pytest.approx(predictor.predict(hist, promo_days=["2019-10-05"])["1"]["forecast"])
    assert "promo_days_unknown" not in got["warnings"]


def test_predictor_weekly_average_uses_up_to_four_weeks(tmp_path):
    predictor = _promo_predictor(tmp_path)
    long = _history("2020-05-01", 35)
    long.loc[long.index[-7:], "purchase"] = 100
    got = predictor.predict(long, promo_days=[])["1"]
    ref = long.tail(28)
    assert got["baseline_last_week"] == pytest.approx(700)
    assert got["baseline_weekly_average"] == pytest.approx(ref["purchase"].sum() / 4)
    assert got["baseline_weekly_average"] != pytest.approx(got["baseline_last_week"])
    assert predictor.predict(_history("2020-05-01", 20), promo_days=[])["1"]["baseline_weekly_average"] == pytest.approx(_history("2020-05-01", 20).tail(14)["purchase"].sum() / 2)
    assert predictor.predict(_history("2020-05-01", 13), promo_days=[])["1"]["baseline_weekly_average"] is None
    gap = _history("2020-05-01", 28).drop(index=10)
    assert predictor.predict(gap, promo_days=[])["1"]["baseline_weekly_average"] == pytest.approx(gap.tail(14)["purchase"].sum() / 2)


def _calendar_predictor(tmp_path, promo_weight=0.5, name="production_model.joblib"):
    daily = _daily(n_days=60)
    windows, _ = make_windows(daily, 7, 7, 1)
    cfg = {"daily_rows": daily, "category_ids": []}
    rows = add_event_features(build_features(windows, cfg, True, False), {"promo_days": []})
    cols = feature_columns(cfg, True, False) + ["ev_target_promo_days", "ev_input_promo_days_last7"]
    for i, r in enumerate(rows):
        r["ev_target_promo_days"] = i % 5
        r["ev_input_promo_days_last7"] = (i + 2) % 5
    x = pd.DataFrame([{c: float(r[c]) for c in cols} for r in rows], columns=cols)
    y = [float(r["y"]) + 30 * r["ev_target_promo_days"] for r in rows]
    model = get_model("linear", None, cols, "raw", shrink=0.2).fit(x, y)
    card = {
        "lookback_days": 7, "horizon_days": 7, "features": cols, "training_categories": [],
        "holidays": [], "use_behavior": True, "use_category": False,
        "events": {"promo_days": []},
        "training_period": {"input_start": "2019-10-01", "target_end": "2019-11-30"},
        "training_range": {"purchase_last7_total": [0, 1e9]},
        "shrink_weight": 0.2,
        "promo_weeks": {"min_days": 3, "shrink_weight": promo_weight},
        "fallback": {"weeks": 2, "threshold": 1.1},
    }
    save_model(model, card, tmp_path / name, tmp_path / name.replace(".joblib", "_card.json"))
    return load_model(tmp_path / name, tmp_path / name.replace(".joblib", "_card.json"))


def test_production_predictor_uses_promo_weight_in_promo_weeks(tmp_path):
    predictor = _calendar_predictor(tmp_path)
    raw = _calendar_predictor(tmp_path, promo_weight=1.0, name="raw_model.joblib")
    hist = _history("2020-05-01", 14)
    calendar = ["2020-05-15", "2020-05-16", "2020-05-17"]
    promo = predictor.predict(hist, promo_days=calendar)["1"]
    normal = predictor.predict(hist, promo_days=[])["1"]
    base = promo["baseline_last_week"]
    assert promo["week_type"] == "promo" and promo["shrink_weight"] == 0.5
    assert normal["week_type"] == "normal" and normal["shrink_weight"] == 0.2
    expected = base + 0.5 * (raw.predict(hist, promo_days=calendar)["1"]["forecast"] - base)
    assert promo["forecast"] == pytest.approx(max(expected, 0.0))
    assert normal["model_forecast"] == pytest.approx(normal["forecast"])


def test_production_predictor_counts_promo_just_ended_as_promo_week(tmp_path):
    predictor = _calendar_predictor(tmp_path)
    got = predictor.predict(_history("2020-05-01", 14), promo_days=["2020-05-10", "2020-05-11", "2020-05-12"])["1"]
    assert got["week_type"] == "promo"
    assert predictor.predict(_history("2020-05-01", 14), promo_days=["2020-05-12", "2020-05-15"])["1"]["week_type"] == "normal"


def test_production_fallback_applies_to_normal_weeks_only(tmp_path):
    predictor = _calendar_predictor(tmp_path)
    hist = _history("2020-05-01", 14)
    calendar = ["2020-05-15", "2020-05-16", "2020-05-17"]
    normal = predictor.predict(hist, promo_days=[], fallback=True)["1"]
    assert normal["forecast"] == pytest.approx(normal["baseline_last_week"])
    assert normal["shrink_weight"] == 0.0
    assert normal["model_forecast"] == pytest.approx(predictor.predict(hist, promo_days=[])["1"]["forecast"])
    promo = predictor.predict(hist, promo_days=calendar, fallback=True)["1"]
    assert promo["forecast"] == pytest.approx(predictor.predict(hist, promo_days=calendar)["1"]["forecast"])


def test_production_predictor_warns_without_promo_calendar(tmp_path):
    predictor = _calendar_predictor(tmp_path)
    assert "promo_calendar_missing" in predictor.predict(_history("2020-05-01", 14))["1"]["warnings"]
    assert "promo_calendar_missing" not in predictor.predict(_history("2020-05-01", 14), promo_days=[])["1"]["warnings"]
    assert "promo_calendar_missing" not in _promo_predictor(tmp_path).predict(_history("2020-05-01", 14))["1"]["warnings"]


def test_check_fallback_ignores_promo_weeks():
    card = {"fallback": {"weeks": 2, "threshold": 1.1}}

    def rec(week, kind, forecast, actual=100.0, base=90.0):
        return {"target_start_date": week, "week_type": kind, "actual": actual, "forecast": forecast, "baseline_last_week": base}

    calm = [rec("2020-05-01", "normal", 95), rec("2020-05-08", "promo", 400), rec("2020-05-15", "normal", 98)]
    got = check_fallback(calm, card)
    assert got["weeks"] == ["2020-05-01", "2020-05-15"] and not got["fallback"]
    bad = [rec("2020-05-01", "normal", 130), rec("2020-05-08", "promo", 100), rec("2020-05-15", "normal", 125)]
    assert check_fallback(bad, card)["fallback"]
    assert not check_fallback(bad[:2], card)["fallback"]
    shielded = [dict(r, forecast=r["baseline_last_week"], model_forecast=r["forecast"]) for r in bad]
    assert check_fallback(shielded, card)["fallback"]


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


def test_rolling_scheme_refits_before_every_origin():
    base = {"source": "product_home", "candidate": "10", "lookback": 7, "model": "linear",
            "target": "relative", "events": "input", "shrink": 0.4}
    once = train_and_predict(base)
    data = once["data"]
    roll = train_and_predict({**base, "fit_scheme": "rolling", "data": data})
    rows, parts = data["rows"], data["parts"]
    val_origins = sorted({rows[i]["input_end_date"] for i in parts["validation"]})
    test_start = data["split"]["test_origin_start"]

    fits = roll["fits"]
    assert [f["cutoff"] for f in fits] == val_origins + [test_start]
    assert all(f["last_target_end"] < f["cutoff"] for f in fits), "no fit sees a target on or after its origin"
    assert [f["n_train"] for f in fits] == sorted(f["n_train"] for f in fits)
    assert roll["n_train"] == fits[-1]["n_train"]
    for f in fits:
        from demandlens.models.train import rolling_fit_indices
        idx = rolling_fit_indices(data, f["cutoff"])
        assert {rows[i]["category_id"] for i in idx} <= set(data["train_categories"])
        assert not set(idx) & data["target_outage"]

    p_once, p_roll = once["predictions"], roll["predictions"]
    first = p_once["input_end_date"] == val_origins[0]
    assert np.allclose(p_once.loc[first, "y_pred"], p_roll.loc[first, "y_pred"])
    later = (p_once["split"] == "validation") & ~first
    assert not np.allclose(p_once.loc[later, "y_pred"], p_roll.loc[later, "y_pred"])
    assert p_roll[["split", "category_id", "input_end_date", "y"]].equals(
        p_once[["split", "category_id", "input_end_date", "y"]])


def test_unknown_fit_scheme_rejected():
    with pytest.raises(ValueError, match="fit_scheme"):
        train_and_predict({"source": "product_home", "candidate": "10", "model": "linear", "fit_scheme": "weekly"})


def test_product_home_rejects_unknown_candidate():
    with pytest.raises(ValueError, match="candidate"):
        train_and_predict({"source": "product_home", "candidate": "5", "lookback": 7, "model": "tree"})
