import numpy as np
import pandas as pd


def _arrays(y_true, y_pred):
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    if y_true.shape != y_pred.shape:
        raise ValueError("y_true and y_pred must have the same shape")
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
