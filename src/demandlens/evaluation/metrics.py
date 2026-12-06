import numpy as np
import pandas as pd


def _arrays(y_true, y_pred):
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    if y_true.shape != y_pred.shape:
        raise ValueError("y_true and y_pred must have the same shape")
    return y_true, y_pred


def _prepare(y_true, y_pred, clip):
    """Arrays ready for scoring; with clip=True negative forecasts become 0."""
    y_true, y_pred = _arrays(y_true, y_pred)
    if clip:
        y_pred = np.clip(y_pred, 0, None)
    return y_true, y_pred


def mae(y_true, y_pred):
    y_true, y_pred = _arrays(y_true, y_pred)
    return float(np.mean(np.abs(y_pred - y_true))) if y_true.size else np.nan


def rmse(y_true, y_pred):
    y_true, y_pred = _arrays(y_true, y_pred)
    return float(np.sqrt(np.mean((y_pred - y_true) ** 2))) if y_true.size else np.nan


def wape(y_true, y_pred):
    y_true, y_pred = _arrays(y_true, y_pred)
    total = np.abs(y_true).sum()
    return float(np.abs(y_pred - y_true).sum() / total) if total else np.nan


def improvement_vs_baseline(y_true, y_pred, y_baseline):
    base = mae(y_true, y_baseline)
    if not base or np.isnan(base):
        return np.nan
    return 1.0 - mae(y_true, y_pred) / base


def improvement_from_mae(mae_value, base_mae):
    """Gain over a reference MAE already computed; NaN when base_mae is 0 or NaN."""
    if not base_mae or np.isnan(base_mae):
        return np.nan
    return 1.0 - mae_value / base_mae


def summarize(y_true, y_pred, baselines=None):
    row = {
        "n": int(np.asarray(y_true).size),
        "mae": mae(y_true, y_pred),
        "rmse": rmse(y_true, y_pred),
        "wape": wape(y_true, y_pred),
    }
    for name, values in (baselines or {}).items():
        row[f"improvement_vs_{name}"] = improvement_vs_baseline(y_true, y_pred, values)
    return row


def per_category_errors(predictions, pred_col="y_pred", baseline_cols=("baseline_last_week", "baseline_weekly_average")):
    rows = []
    for cid, group in predictions.groupby("category_id", sort=True):
        baselines = {c.replace("baseline_", ""): group[c] for c in baseline_cols if c in group}
        rows.append({"category_id": cid, **summarize(group["y"], group[pred_col], baselines)})
    return pd.DataFrame(rows)


def category_beat_summary(y_true, y_pred, y_base, category_ids, clip: bool = True) -> dict:
    yt, yp = _prepare(y_true, y_pred, clip)
    _, yb = _prepare(y_true, y_base, clip)
    d = pd.DataFrame({"c": np.asarray(category_ids), "e": np.abs(yt - yp), "a": np.abs(yt - yb)}).groupby("c")[["e", "a"]].mean()
    imp = 1 - d["e"] / d["a"].replace(0, np.nan)
    return {"median_cat_improve_vs_A": float(imp.median()), "share_cats_beating_A": float((d["e"] < d["a"]).mean())}


def _log_mean_ratio(e, a, weights=None):
    e, a = np.asarray(e, dtype=float), np.asarray(a, dtype=float)
    w = np.ones_like(e) if weights is None else np.asarray(weights, dtype=float)
    ok = (e > 0) & (a > 0)
    w = np.where(ok, w, 0.0)
    total = w.sum(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        logs = np.where(ok, np.log(np.where(ok, e, 1.0) / np.where(ok, a, 1.0)), 0.0)
        return np.where(total > 0, (w * logs).sum(axis=0) / total, np.nan)


def avg_relative_mae(y_true, y_pred, y_base, category_ids):
    yt, yp = _arrays(y_true, y_pred)
    _, yb = _arrays(y_true, y_base)
    d = (pd.DataFrame({"c": np.asarray(category_ids), "e": np.abs(yt - yp), "a": np.abs(yt - yb)})
         .groupby("c")[["e", "a"]].mean())
    return float(np.exp(_log_mean_ratio(d["e"].to_numpy(), d["a"].to_numpy())))


def _cell_matrix(frame, value, cat_col, origin_col):
    m = frame.pivot(index=cat_col, columns=origin_col, values=value)
    if m.isna().any().any():
        raise ValueError("bootstrap needs every category on every origin (a complete grid)")
    return m.sort_index(axis=0).sort_index(axis=1)


def bootstrap_improvement(frame, forecasts, reference, compare_to=None, n_boot=2000, level=0.9,
                          seed=42, y_col="y", cat_col="category_id", origin_col="input_end_date"):
    names = list(forecasts)
    y = _cell_matrix(frame, y_col, cat_col, origin_col).to_numpy(dtype=float)
    err = {n: np.abs(_cell_matrix(frame, n, cat_col, origin_col).to_numpy(dtype=float) - y)
           for n in names + [reference]}
    n_cat, n_origin = y.shape
    rng = np.random.default_rng(seed)
    wc = np.stack([np.bincount(rng.integers(0, n_cat, n_cat), minlength=n_cat) for _ in range(n_boot)]).astype(float)
    wo = np.stack([np.bincount(rng.integers(0, n_origin, n_origin), minlength=n_origin) for _ in range(n_boot)]).astype(float)
    ones_c, ones_o = np.ones((1, n_cat)), np.ones((1, n_origin))

    def scores(e, a, c_w, o_w):
        pooled = 1 - ((c_w @ e) * o_w).sum(axis=1) / ((c_w @ a) * o_w).sum(axis=1)
        e_cat, a_cat = e @ o_w.T, a @ o_w.T
        avg_rel = 1 - np.exp(_log_mean_ratio(e_cat, a_cat, c_w.T))
        return {"pooled": pooled, "avg_rel": avg_rel}

    point = {n: scores(err[n], err[reference], ones_c, ones_o) for n in names}
    draws = {n: scores(err[n], err[reference], wc, wo) for n in names}
    lo_q, hi_q = (1 - level) / 2, 1 - (1 - level) / 2
    rows = []
    for n in names:
        for metric in ("pooled", "avg_rel"):
            d = draws[n][metric]
            row = {"forecast": n, "metric": metric, "estimate": float(point[n][metric][0]),
                   "lo": float(np.nanquantile(d, lo_q)), "hi": float(np.nanquantile(d, hi_q)),
                   "level": level, "n_boot": n_boot, "n_categories": n_cat, "n_origins": n_origin}
            if compare_to is not None:
                diff = d - draws[compare_to][metric]
                row.update({
                    "diff_vs": compare_to,
                    "diff_estimate": float(point[n][metric][0] - point[compare_to][metric][0]),
                    "diff_lo": float(np.nanquantile(diff, lo_q)),
                    "diff_hi": float(np.nanquantile(diff, hi_q)),
                    "share_draws_higher": float(np.mean(diff > 0)),
                })
            rows.append(row)
    return pd.DataFrame(rows)


def per_category_table(df, baseline_df=None, clip=True, key="sample_id"):
    """Per-category error table (E5). df needs sample_id, category_id, y_true, y_pred.
    baseline_df (same sample_ids) adds baseline MAE and improvement."""
    keys = [key] if isinstance(key, str) else list(key)
    work = df[list(dict.fromkeys(keys + ["category_id", "y_true", "y_pred"]))].copy()
    if baseline_df is not None:
        base = baseline_df[keys + ["y_pred"]].rename(columns={"y_pred": "y_base"})
        work = work.merge(base, on=keys, how="left", validate="one_to_one")
        if work["y_base"].isna().any():
            raise ValueError(f"{'/'.join(keys)} mismatch between model and baseline predictions")

    rows = []
    for cid, g in work.groupby("category_id"):
        yt, yp = _prepare(g["y_true"], g["y_pred"], clip)
        mean_true = float(yt.mean())
        row = {
            "category_id": cid,
            "n_weeks": int(yt.size),
            "mean_true": mean_true,
            "std_true": float(yt.std(ddof=0)),
            "cv": float(yt.std(ddof=0) / mean_true) if mean_true > 0 else float("nan"),
            "zero_week_ratio": float((yt == 0).mean()),
            "mae": mae(yt, yp),
            "rmse": rmse(yt, yp),
            "wape": wape(yt, yp),
            "total_abs_error": float(np.abs(yt - yp).sum()),
        }
        if baseline_df is not None:
            _, yb = _prepare(g["y_true"], g["y_base"], clip)
            base_mae = mae(yt, yb)
            row["baseline_mae"] = base_mae
            row["improvement_vs_baseline"] = improvement_from_mae(row["mae"], base_mae)
        rows.append(row)

    out = pd.DataFrame(rows)
    total_err = out["total_abs_error"].sum()
    out["error_share"] = out["total_abs_error"] / total_err if total_err > 0 else float("nan")
    return out.sort_values("mae", ascending=False).reset_index(drop=True)


def per_origin_errors(df, clip=True):
    """One row per forecast origin (input_end_date), all categories pooled."""
    rows = []
    for origin, g in df.groupby("input_end_date"):
        yt, yp = _prepare(g["y_true"], g["y_pred"], clip)
        rows.append({"origin": origin, "n_categories": int(yt.size), "total_true": float(yt.sum()),
                     "mae": mae(yt, yp), "rmse": rmse(yt, yp), "wape": wape(yt, yp)})
    return pd.DataFrame(rows).sort_values("origin").reset_index(drop=True)


def spread_summary(values):
    """Distribution summary of a set of numbers (e.g. MAE per origin); NaNs ignored."""
    v = np.asarray(values, dtype=float)
    v = v[~np.isnan(v)]
    keys = ["mean", "std", "median", "q25", "q75", "min", "max"]
    if v.size == 0:
        return {**{k: float("nan") for k in keys}, "n": 0}
    return {"n": int(v.size), "mean": float(v.mean()),
            "std": float(v.std(ddof=1)) if v.size > 1 else float("nan"),
            "median": float(np.median(v)), "q25": float(np.quantile(v, 0.25)),
            "q75": float(np.quantile(v, 0.75)), "min": float(v.min()), "max": float(v.max())}