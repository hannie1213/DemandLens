"""Tests for M6: metric helpers and the E1-E7 table builders.

Everything here runs on hand-written frames; no model is trained and no file is
read. Experiment arms that would otherwise train are replaced by stubs, so the
suite stays in the sub-second range.
"""

import re

import numpy as np
import pandas as pd
import pytest

from demandlens.evaluation import ablation
from demandlens.evaluation.ablation import (
    TABLE_COLS,
    _engine_split,
    _paired_errors,
    _rules_from_tree,
    _table_from_frames,
    e4_lookback_comparison,
    e5_category_errors,
    e1_model_comparison,
    error_by_size,
    error_by_weekday,
    format_tree_rules,
    list_entries,
    origin_spread,
    prediction_interval,
    run_experiment,
)
from demandlens.evaluation.metrics import (
    avg_relative_mae,
    bootstrap_improvement,
    category_beat_summary,
    improvement_from_mae,
    per_category_table,
    per_origin_errors,
    spread_summary,
)


def _grid(n_cat=12, n_origin=5, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for c in range(n_cat):
        scale = 10.0 ** (c % 4)
        for o in range(n_origin):
            y = scale * (5 + rng.integers(0, 5))
            rows.append({"category_id": str(c), "input_end_date": f"2020-01-0{o + 1}", "y": y,
                         "A": y + scale * rng.normal(0, 2), "good": y + scale * rng.normal(0, 1),
                         "bad": y + scale * rng.normal(0, 3)})
    return pd.DataFrame(rows)


def test_avg_relative_mae_is_scale_free_and_geometric():
    y, p, b, c = [10, 10, 1000, 1000], [11, 9, 1020, 980], [12, 8, 1010, 990], ["a", "a", "b", "b"]
    assert avg_relative_mae(y, p, b, c) == pytest.approx(1.0), "0.5 and 2 average to 1 geometrically"
    assert improvement_from_mae(np.mean(np.abs(np.subtract(p, y))), np.mean(np.abs(np.subtract(b, y)))) < 0
    scaled = [v * 1000 if cid == "a" else v for v, cid in zip(y, c)]
    scaled_p = [v * 1000 if cid == "a" else v for v, cid in zip(p, c)]
    scaled_b = [v * 1000 if cid == "a" else v for v, cid in zip(b, c)]
    assert avg_relative_mae(scaled, scaled_p, scaled_b, c) == pytest.approx(1.0)


def test_avg_relative_mae_skips_categories_without_a_log_ratio():
    y, p, b, c = [5, 5, 10, 10], [5, 5, 11, 9], [6, 4, 12, 8], ["exact", "exact", "x", "x"]
    assert avg_relative_mae(y, p, b, c) == pytest.approx(0.5)


def test_bootstrap_point_matches_direct_scores_and_is_bracketed():
    g = _grid()
    t = bootstrap_improvement(g, ["good", "bad"], "A", compare_to="good", n_boot=300, seed=1)
    good = t[(t.forecast == "good")].set_index("metric")
    pooled = 1 - np.abs(g.good - g.y).mean() / np.abs(g.A - g.y).mean()
    rel = 1 - avg_relative_mae(g.y, g.good, g.A, g.category_id)
    assert good.loc["pooled", "estimate"] == pytest.approx(pooled)
    assert good.loc["avg_rel", "estimate"] == pytest.approx(rel)
    assert (t.lo <= t.estimate).all() and (t.estimate <= t.hi).all()
    assert (good["diff_estimate"] == 0).all() and (good["share_draws_higher"] == 0).all()
    bad = t[t.forecast == "bad"].set_index("metric")
    assert (bad["diff_estimate"] < 0).all() and (bad["share_draws_higher"] < 0.5).all()
    again = bootstrap_improvement(g, ["good", "bad"], "A", compare_to="good", n_boot=300, seed=1)
    pd.testing.assert_frame_equal(t, again)


def test_bootstrap_requires_a_complete_grid():
    g = _grid().iloc[1:]
    with pytest.raises(ValueError, match="complete grid"):
        bootstrap_improvement(g, ["good"], "A")


def _category_csv(spec, origin="2020-01-26"):
    """M5-style prediction frame: one row per (category, week), y_true/y_pred."""
    return pd.DataFrame({
        "sample_id": [f"{cid}-{origin}-{i}" for i, (cid, _, _, _) in enumerate(spec)],
        "category_id": [cid for cid, _, _, _ in spec],
        "input_end_date": origin,
        "target_start_date": "2020-02-02",
        "target_end_date": "2020-02-08",
        "split": "val",
        "y_true": [float(t) for _, t, _, _ in spec],
        "y_pred": [float(p) for _, t, p, _ in spec],
    })


def _engine_frame(spec, lookback=7, origin="2020-01-26"):
    """Engine-style frame: y / y_pred plus both baselines."""
    return pd.DataFrame({
        "category_id": [cid for cid, _, _, _ in spec],
        "input_end_date": origin,
        "lookback": lookback,
        "y": [float(t) for _, t, _, _ in spec],
        "y_pred": [float(p) for _, _, p, _ in spec],
        "baseline_last_week": [float(b) for _, _, _, b in spec],
        "baseline_weekly_average": [float(b) for _, _, _, b in spec],
    })


# metrics


def test_improvement_from_mae_reports_gain_and_missing_base():
    assert improvement_from_mae(90.0, 100.0) == pytest.approx(0.1)
    assert improvement_from_mae(110.0, 100.0) == pytest.approx(-0.1)
    assert np.isnan(improvement_from_mae(1.0, 0.0))
    assert np.isnan(improvement_from_mae(1.0, float("nan")))


def test_per_category_table_error_share_sums_to_one():
    df = pd.DataFrame({
        "sample_id": ["a1", "a2", "b1", "b2"],
        "category_id": ["a", "a", "b", "b"],
        "y_true": [10.0, 10.0, 10.0, 10.0],
        "y_pred": [11.0, 9.0, 3.0, 17.0],
    })
    table = per_category_table(df)

    assert table["error_share"].sum() == pytest.approx(1.0)
    assert list(table["category_id"]) == ["b", "a"], "sorted by MAE, worst first"
    assert table.loc[0, "error_share"] == pytest.approx(14 / 16)
    assert table["n_weeks"].tolist() == [2, 2]


def test_per_category_table_marks_all_zero_and_flat_categories():
    df = pd.DataFrame({
        "sample_id": ["z1", "z2", "f1", "f2"],
        "category_id": ["zero", "zero", "flat", "flat"],
        "y_true": [0.0, 0.0, 5.0, 5.0],
        "y_pred": [0.0, 0.0, 5.0, 5.0],
    })
    table = per_category_table(df).set_index("category_id")

    assert table.loc["zero", "zero_week_ratio"] == pytest.approx(1.0)
    assert np.isnan(table.loc["zero", "cv"]), "cv is undefined when the mean is 0"
    assert np.isnan(table.loc["zero", "wape"]), "wape is undefined when the total is 0"
    assert table.loc["flat", "cv"] == pytest.approx(0.0)


def test_per_category_table_compares_with_baseline_by_sample_id():
    df = _category_csv([("a", 10, 11, None), ("a", 10, 9, None)])
    baseline = df.assign(y_pred=[20.0, 20.0])[["sample_id", "y_pred"]]
    table = per_category_table(df, baseline).set_index("category_id")

    assert table.loc["a", "baseline_mae"] == pytest.approx(10.0)
    assert table.loc["a", "mae"] == pytest.approx(1.0)
    assert table.loc["a", "improvement_vs_baseline"] == pytest.approx(0.9)


def test_per_category_table_rejects_unmatched_baseline():
    df = _category_csv([("a", 10, 11, None)])
    baseline = df.assign(sample_id="other")[["sample_id", "y_pred"]]

    with pytest.raises(ValueError, match="sample_id mismatch"):
        per_category_table(df, baseline)


def test_per_origin_errors_returns_one_row_per_origin():
    first = _category_csv([("a", 10, 12, None), ("b", 20, 20, None)], origin="2020-01-05")
    second = _category_csv([("a", 10, 8, None), ("b", 20, 24, None)], origin="2020-01-12")
    table = per_origin_errors(pd.concat([second, first], ignore_index=True))

    assert list(table["origin"]) == ["2020-01-05", "2020-01-12"], "sorted by origin"
    assert table["n_categories"].tolist() == [2, 2]
    assert table["mae"].tolist() == pytest.approx([1.0, 3.0])


def test_spread_summary_handles_empty_single_and_spread_values():
    empty = spread_summary([])
    assert empty["n"] == 0
    assert all(np.isnan(empty[k]) for k in ("mean", "std", "median", "q25", "q75", "min", "max"))

    single = spread_summary([7.0])
    assert single["mean"] == pytest.approx(7.0)
    assert np.isnan(single["std"]), "one sample has no spread"

    spread = spread_summary([1.0, float("nan"), 2.0, 3.0])
    assert spread["n"] == 3, "NaN entries are ignored"
    assert spread["median"] == pytest.approx(2.0)
    assert spread["q25"] == pytest.approx(1.5)
    assert spread["q75"] == pytest.approx(2.5)


def test_category_beat_summary_counts_categories_not_rows():
    summary = category_beat_summary(
        y_true=[10.0, 10.0, 10.0, 10.0],
        y_pred=[10.0, 10.0, 1.0, 19.0],
        y_base=[12.0, 12.0, 9.0, 11.0],
        category_ids=["a", "a", "b", "b"],
    )
    assert summary["share_cats_beating_A"] == pytest.approx(0.5), "one of two categories wins"
    # category a: errors halved (+1.0); category b: errors ninefold (-8.0); median -3.5
    assert summary["median_cat_improve_vs_A"] == pytest.approx(-3.5)


# ablation tables


def test_arm_table_has_the_published_columns_and_a_zero_reference():
    frames = {
        "ref": _engine_frame([("a", 10, 11, 12), ("b", 20, 22, 21)]),
        "arm": _engine_frame([("a", 10, 14, 12), ("b", 20, 30, 21)]),
    }
    table = _table_from_frames(frames, "ref")

    assert list(table.columns) == TABLE_COLS
    assert table.loc[table["arm"] == "ref", "delta_mae_vs_reference"].iloc[0] == pytest.approx(0.0)
    assert table.loc[table["arm"] == "arm", "delta_mae_vs_reference"].iloc[0] == pytest.approx(5.5)
    assert table.loc[table["arm"] == "ref", "share_cats_better_than_reference"].iloc[0] == pytest.approx(0.0)


def test_lookback_table_scores_only_shared_samples(monkeypatch):
    """L28 cannot forecast the shorter-history category, so only 'a' is compared."""

    def stub(split="val", **switches):
        spec = [("a", 10, 12, 11), ("b", 20, 24, 20)]
        if switches["lookback"] == 28:
            spec = spec[:1]
        return _engine_frame(spec, switches["lookback"])
    monkeypatch.setattr(ablation, "_experiment_run", stub)
    table = e4_lookback_comparison("val").set_index("arm")

    assert list(table.index) == ["L7", "L14", "L28"]
    assert table.loc["L28", "n_available"] == 1, "rows this arm could actually predict"
    assert table.loc["L7", "n_available"] == 2
    assert set(table["n_samples"]) == {1}, "every arm scored on the shared sample"


def test_arms_use_the_rolling_fit_scheme_of_model_selection(monkeypatch):
    import demandlens.models.train as train

    seen = []

    def fake(config):
        seen.append(config)
        return {"predictions": _engine_frame([("a", 10, 12, 11)], config["lookback"]).assign(split="validation")}
    monkeypatch.setattr(train, "train_and_predict", fake)
    ablation._experiment_run("val", use_behavior=False)

    base = ablation.EXPERIMENT_BASE
    assert seen[0]["fit_scheme"] == "rolling"
    assert seen[0]["use_behavior"] is False
    assert {k: seen[0][k] for k in base if k != "use_behavior"} == {k: v for k, v in base.items() if k != "use_behavior"}


def test_engine_split_accepts_both_names_and_rejects_others():
    assert _engine_split("val") == "validation"
    assert _engine_split("validation") == "validation"
    assert _engine_split("test") == "test"
    with pytest.raises(ValueError, match="Unknown split"):
        _engine_split("train")


def test_e1_reports_groups_and_leaves_baseline_improvement_empty():
    rows = []
    for cid, true, base, tree in (("1", 10, 12, 10), ("2", 20, 18, 20)):
        for model, pred in (("baseline_A", base), ("tree", tree)):
            rows.append({
                "sample_id": f"{cid}-{model}", "category_id": cid,
                "input_end_date": "2020-01-26", "target_start_date": "2020-02-02",
                "target_end_date": "2020-02-08", "split": "val",
                "model": model, "config_name": f"{model}_cfg",
                "y_true": float(true), "y_pred": float(pred),
            })
    preds = pd.DataFrame(rows)

    table = e1_model_comparison(preds, "val", {"1": "seen", "2": "held_out"})

    assert set(table["group"]) == {"all", "seen", "held_out"}
    overall = table[table["group"] == "all"].set_index("label")
    assert overall.loc["tree", "improve_vs_A"] == pytest.approx(1.0)
    assert np.isnan(overall.loc["baseline_A", "improve_vs_A"])
    assert overall.loc["tree", "share_cats_beating_A"] == pytest.approx(1.0)


def test_e1_names_each_config_and_matches_baseline_b_on_lookback():
    rows = []
    for cid, true, tree, base_a, base_b in (("1", 10, 11, 13, 12), ("2", 20, 22, 18, 24)):
        for model, cfg, pred in (("tree", "tree_L7_input", tree),
                                 ("baseline_A", "baseline_A_L7", base_a),
                                 ("baseline_B", "baseline_B_L7", base_b)):
            rows.append({
                "sample_id": f"{cid}-{model}", "category_id": cid,
                "input_end_date": "2020-01-25", "target_start_date": "2020-02-02",
                "target_end_date": "2020-02-08", "split": "val",
                "model": model, "config_name": cfg,
                "y_true": float(true), "y_pred": float(pred),
            })
    overall = e1_model_comparison(pd.DataFrame(rows), "val")
    overall = overall[overall["group"] == "all"].set_index("label")

    assert overall.loc["tree", "config_name"] == "tree_L7_input"
    assert overall.loc["baseline_A", "config_name"] == "baseline_A_L7"
    # tree error 1.5 against baseline B error 3.0, so B is beaten by half its error
    assert overall.loc["tree", "improve_vs_B"] == pytest.approx(0.5)
    assert np.isnan(overall.loc["baseline_A", "improve_vs_B"])
    assert np.isnan(overall.loc["B_L7", "improve_vs_B"]), "a reference row has no improvement of its own"


def test_e5_keeps_the_group_column_when_groups_are_given():
    common = {"sample_id": "a", "category_id": "1", "input_end_date": "2020-01-26",
              "target_start_date": "2020-02-02", "target_end_date": "2020-02-08",
              "split": "val", "y_true": 10.0}
    preds = pd.DataFrame([
        {**common, "model": "final", "config_name": "final_w0.1", "y_pred": 11.0},
        {**common, "model": "baseline_A", "config_name": "baseline_A_L7", "y_pred": 13.0},
    ])
    table = e5_category_errors(preds, "val", groups={"1": "held_out"})

    assert table["group"].tolist() == ["held_out"]
    assert table["improvement_vs_baseline"].iloc[0] == pytest.approx(2 / 3)


def test_e5_matches_cells_when_model_and_baseline_lookbacks_differ():
    common = {"category_id": "1", "input_end_date": "2020-01-26", "target_start_date": "2020-02-02",
              "target_end_date": "2020-02-08", "split": "val", "y_true": 10.0}
    preds = pd.DataFrame([
        {**common, "sample_id": "1_2020-01-26_L14", "model": "final", "config_name": "final_L14", "y_pred": 11.0},
        {**common, "sample_id": "1_2020-01-26_L7", "model": "baseline_A", "config_name": "baseline_A_L7", "y_pred": 13.0},
    ])
    table = e5_category_errors(preds, "val")

    assert table["baseline_mae"].iloc[0] == pytest.approx(3.0)
    assert table["improvement_vs_baseline"].iloc[0] == pytest.approx(2 / 3)


def _preds_with_baseline(spec, model="final"):
    """final + baseline_A rows sharing sample ids, as M5's files do.

    spec: (category_id, target_start_date, y_true, model_pred, base_pred)
    """
    rows = []
    for i, (cid, target, true, pred, base) in enumerate(spec):
        common = {
            "sample_id": f"s{i}", "category_id": cid, "input_end_date": "2020-01-25",
            "target_start_date": target, "target_end_date": "2020-02-08",
            "split": "val", "y_true": float(true),
        }
        rows.append({**common, "model": model, "config_name": f"{model}_cfg", "y_pred": float(pred)})
        rows.append({**common, "model": "baseline_A", "config_name": "baseline_A_L7", "y_pred": float(base)})
    return pd.DataFrame(rows)


def test_paired_errors_keeps_only_shared_samples():
    preds = _preds_with_baseline([("1", "2020-02-02", 10, 12, 15),
                                  ("2", "2020-02-02", 20, 26, 20)])
    preds = preds[~((preds["sample_id"] == "s1") & (preds["model"] == "baseline_A"))]
    paired = _paired_errors(preds, "val", "final")

    assert len(paired) == 1, "the sample without a baseline row is dropped"
    assert paired["category_id"].tolist() == ["1"]
    assert paired["y_base"].tolist() == [15.0]


def test_error_by_weekday_splits_week_starts():
    preds = _preds_with_baseline([
        ("1", "2020-02-02", 10, 20, 15),   # Sunday: model 10 off, baseline 5 off
        ("1", "2020-02-03", 10, 8, 15),    # Monday: model 2 off, baseline 5 off
    ])
    table = error_by_weekday(preds, "val").set_index("weekday")

    assert set(table.index) == {"Sunday", "Monday"}
    assert table.loc["Sunday", "mae"] == pytest.approx(10.0)
    assert table.loc["Monday", "mae"] == pytest.approx(2.0)
    assert table.loc["Monday", "share_cats_beating_A"] == pytest.approx(1.0)
    assert table.loc["Sunday", "share_cats_beating_A"] == pytest.approx(0.0)


def test_error_by_size_buckets_on_mean_weekly_level():
    preds = _preds_with_baseline([
        ("tiny", "2020-02-02", 0, 0, 1),    # mean 0.5 -> "<1"
        ("tiny", "2020-02-09", 1, 1, 1),
        ("mid", "2020-02-02", 40, 44, 40),  # mean 50 -> "10-100"
        ("mid", "2020-02-09", 60, 60, 70),
    ])
    table = error_by_size(preds, "val").set_index("size")

    assert list(table.index) == ["<1", "10-100"], "only buckets that occur are kept"
    assert table.loc["10-100", "n_categories"] == 1
    assert table.loc["10-100", "n_samples"] == 2
    assert table.loc["10-100", "mae"] == pytest.approx(2.0), "(4 + 0) / 2"
    assert table.loc["10-100", "wape"] == pytest.approx(4 / 100)
    assert table.loc["10-100", "share_cats_beating_A"] == pytest.approx(1.0)


def test_run_experiment_rejects_unknown_names_and_missing_predictions():
    with pytest.raises(ValueError, match="Unknown experiment"):
        run_experiment("E9")
    with pytest.raises(ValueError, match="predictions"):
        run_experiment("E1", {"split": "val"})


# prediction interval


def test_prediction_interval_band_matches_residual_quantile():
    # one row per (category, week), as in the real files: four categories, four residuals
    spec = [("1", "2020-02-02", 10, 10, 10), ("2", "2020-02-02", 10, 12, 12),
            ("3", "2020-02-02", 10, 14, 14), ("4", "2020-02-02", 10, 16, 16)]
    preds = _preds_with_baseline(spec)
    table = prediction_interval(preds, "val", levels=(0.5, 1.0)).set_index("level")

    assert table.loc[1.0, "band"] == pytest.approx(6.0), "largest absolute residual"
    assert table.loc[0.5, "band"] == pytest.approx(3.0), "median of 0, 2, 4, 6"
    assert "coverage_all" not in table.columns, "in-sample coverage equals the level by construction"
    assert table.loc[1.0, "n_origins"] == 1
    assert np.isnan(table.loc[1.0, "coverage_loo_mean"]), "nothing to hold out with one origin"


def test_prediction_interval_reports_held_out_origin_coverage():
    spec = []
    for origin, err in (("2020-02-02", 1), ("2020-02-09", 9)):
        for cid in ("1", "2", "3"):
            spec.append((cid, origin, 10, 10 + err, 10))
    table = prediction_interval(_preds_with_baseline(spec), "val", levels=(0.5,)).iloc[0]

    assert table["band"] == pytest.approx(5.0), "median of six residuals, 1s and 9s"
    # the band built without the hard origin (9s) still covers the easy one (1s),
    # and the band built without the easy origin (1s) misses the hard one entirely
    assert table["coverage_loo_max"] == pytest.approx(1.0)
    assert table["coverage_loo_min"] == pytest.approx(0.0)
    assert table["coverage_loo_mean"] == pytest.approx(0.5)


def test_prediction_interval_needs_the_model_in_the_files():
    preds = _preds_with_baseline([("1", "2020-02-02", 10, 10, 10)], model="tree")
    with pytest.raises(ValueError, match="final"):
        prediction_interval(preds, "val", model="final")


def test_prediction_interval_on_test_takes_the_band_from_validation():
    rows = []
    for cid, val_err, test_err in (("1", 0.0, 100.0), ("2", 1.0, 200.0)):
        for split, target, err in (("val", "2020-02-02", val_err), ("test", "2020-02-08", test_err)):
            rows.append({
                "sample_id": f"{cid}-{split}", "category_id": cid,
                "input_end_date": "2020-01-25", "target_start_date": target,
                "target_end_date": "2020-02-15", "split": split,
                "model": "final", "config_name": "final_w0.1",
                "y_true": 10.0, "y_pred": 10.0 + err,
            })
    table = prediction_interval(pd.DataFrame(rows), "test", levels=(1.0,)).iloc[0]

    assert table["band"] == pytest.approx(1.0), "the validation residuals 0 and 1, not the test residuals"
    assert table["n_samples"] == 2
    assert np.isnan(table["coverage_loo_mean"]), "leave-one-origin-out belongs to the validation split"


# decision tree rules


def _small_tree():
    from sklearn.tree import DecisionTreeRegressor

    X = pd.DataFrame({"purchase_last7_total": [1.0, 2.0, 3.0, 40.0, 50.0, 60.0],
                      "views_last7_total": [5.0, 9.0, 5.0, 9.0, 5.0, 9.0]})
    y = np.array([-0.5, -0.4, -0.6, 0.5, 0.4, 0.6])
    return DecisionTreeRegressor(max_depth=2, min_samples_leaf=1, random_state=0).fit(X, y)


def test_rules_from_tree_returns_most_populated_leaves():
    tree = _small_tree()
    table = _rules_from_tree(tree, names=["purchase_last7_total", "views_last7_total"])

    assert table["n_train"].sum() <= 6
    assert table["n_train"].is_monotonic_decreasing, "largest leaves first"
    assert table["share_train"].sum() <= 1.0 + 1e-9
    assert set(table["depth"]) <= {0, 1, 2}


def test_rules_inverse_transform_log_thresholds():
    tree = _small_tree()
    logged = _rules_from_tree(tree, names=["purchase_last7_total", "views_last7_total"],
                              log_features=("purchase_last7_total",))
    plain = _rules_from_tree(tree, names=["purchase_last7_total", "views_last7_total"])

    def first_threshold(table):
        """Leftmost purchase split of the first rule that uses it (a path can use it twice)."""
        rule = next(r for r in table["rule"] if "purchase_last7_total <=" in r)
        return float(re.search(r"purchase_last7_total <= ([-\d.]+)", rule).group(1))

    assert first_threshold(logged) == pytest.approx(np.expm1(first_threshold(plain)), rel=1e-3)


def test_rules_multiplier_is_exp_of_leaf_value():
    table = _rules_from_tree(_small_tree(), names=["a", "b"])
    assert np.allclose(table["multiplier"], np.exp(table["leaf_logratio"]))


def test_format_tree_rules_writes_header_and_every_rule():
    table = _rules_from_tree(_small_tree(), names=["a", "b"], max_rules=2)
    text = format_tree_rules(table, {"n_train": 6, "n_leaves": 4, "max_depth": 2, "n_features": 2})

    assert "training windows 6" in text
    assert text.count("IF ") == 2
    assert "(1 + forecast) = (1 + last week) x" in text


# origin spread and entry labels


def _labelled_preds(rows):
    """M5-style frame from (model, config, category, origin, target, y_true, y_pred)."""
    return pd.DataFrame([
        {"sample_id": f"{m}-{c}-{o}", "category_id": c, "input_end_date": o,
         "target_start_date": t, "target_end_date": t, "split": "val",
         "model": m, "config_name": cfg, "y_true": float(y), "y_pred": float(p)}
        for m, cfg, c, o, t, y, p in rows
    ])


def test_origin_spread_counts_the_origins_that_beat_baseline():
    rows = []
    for origin, target, err_model, err_base in (("2020-01-25", "2020-02-02", 1.0, 5.0),
                                                ("2020-02-01", "2020-02-09", 5.0, 1.0)):
        for cid in ("1", "2"):
            rows.append(("final", "final_w0.1", cid, origin, target, 10.0, 10.0 + err_model))
            rows.append(("baseline_A", "baseline_A_L7", cid, origin, target, 10.0, 10.0 + err_base))
    table = origin_spread(_labelled_preds(rows), "val").set_index("model")

    assert table.loc["final", "n_origins"] == 2
    assert table.loc["final", "mae_mean"] == pytest.approx(3.0), "(1 + 5) / 2"
    assert table.loc["final", "share_origins_better_than_A"] == pytest.approx(0.5)
    assert np.isnan(table.loc["baseline_A", "share_origins_better_than_A"])


def test_list_entries_rejects_two_configs_under_one_label():
    preds = _labelled_preds([
        ("knn", "knn_a", "1", "2020-01-25", "2020-02-02", 10.0, 11.0),
        ("knn", "knn_b", "1", "2020-01-25", "2020-02-02", 10.0, 12.0),
    ])
    with pytest.raises(ValueError, match="more than one config"):
        list_entries(preds)
