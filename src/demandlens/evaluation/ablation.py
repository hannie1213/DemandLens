"""ablation.py - M6: E1-E7 experiment logic, explanation and final test evaluation.

Two kinds of experiment live here. E1 and E5 only score the prediction files M5
already wrote, so they are cheap. E2, E3, E4 and E7 change one setting at a time
on top of EXPERIMENT_BASE and train that arm through M5's engine, so every arm
differs from the others in exactly one switch.

`permutation_importance` explains a model fitted by the same engine; it reshuffles
one feature at a time and reports the MAE increase, which per 4.9 says which
inputs the forecast relies on, not why purchases moved. E6 (tuning) belongs to M5
and is deliberately not implemented here.

Entry point: run_experiment(name, config) returns one table per experiment name.
"""
from __future__ import annotations
import json
import re
from pathlib import Path
import pandas as pd

from functools import reduce
import numpy as np
from .metrics import (avg_relative_mae, category_beat_summary, improvement_from_mae, per_category_table,
                      per_origin_errors, spread_summary, summarize)

REQUIRED_COLS = [
    "sample_id", "category_id", "input_end_date", "target_start_date",
    "target_end_date", "split", "model", "config_name", "y_true", "y_pred",
]
VALID_SPLITS = {"train", "val", "test"}
SPLIT_ALIASES = {"validation": "val"}
DATE_COLS = ["input_end_date", "target_start_date", "target_end_date"]

# Model names used in M5's prediction files
BASELINE_A = "baseline_A"   # last week's total
BASELINE_B = "baseline_B"   # weekly average over the lookback window
FINAL = "final"
REQUIRED_MODELS = ("knn", "tree", "rf")
EXTENSION_MODELS = ("linear", "svr", "ada", "xgb", "lgbm", "cat")


def lookback_of(config_name):
    """Lookback days from a config name (e.g. rf_raw_L7_input -> 7), or None."""
    m = re.search(r"(?:^|_)L(\d+)(?:_|$)", config_name)
    return int(m.group(1)) if m else None


def load_category_groups(path) -> dict:
    """Map category_id (str) -> "seen" / "held_out" from the category split JSON."""
    d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    out = {str(c): "seen" for c in d["seen"]}
    out.update({str(c): "held_out" for c in d["held_out"]})
    return out


def validate_predictions(df: pd.DataFrame) -> pd.DataFrame:
    """Check and normalise a prediction table; report all problems at once."""
    problems = []
    missing = [c for c in REQUIRED_COLS if c not in df.columns]
    if missing:
        raise ValueError(f"Missing columns: {missing}")

    df = df.copy()
    df["split"] = df["split"].replace(SPLIT_ALIASES)
    df["category_id"] = df["category_id"].astype(str)
    for c in DATE_COLS:
        df[c] = pd.to_datetime(df[c], errors="coerce")
        if df[c].isna().any():
            problems.append(f"{c} has unparseable dates")

    bad_split = set(df["split"].unique()) - VALID_SPLITS
    if bad_split:
        problems.append(f"Invalid split values: {bad_split}")

    if df[["y_true", "y_pred"]].isna().any().any():
        problems.append("y_true / y_pred contain missing values")
    elif (df["y_true"] < 0).any():
        problems.append("y_true contains negative values")

    dup = df.duplicated(["sample_id", "model", "config_name"])
    if dup.any():
        problems.append(f"{int(dup.sum())} duplicate (sample_id, model, config_name) rows")

    if (df["target_start_date"] <= df["input_end_date"]).any():
        problems.append("target_start_date <= input_end_date (possible leakage)")
    if (df["target_end_date"] < df["target_start_date"]).any():
        problems.append("target_end_date < target_start_date")

    if problems:
        raise ValueError("Prediction file validation failed:\n - " + "\n - ".join(problems))
    return df


def check_nonoverlap(df: pd.DataFrame, horizon_days: int = 7) -> None:
    """Val/test targets of one (category, split, model, config) must not overlap."""
    for key, g in df[df["split"].isin(["val", "test"])].groupby(
        ["category_id", "split", "model", "config_name"]
    ):
        gaps = g["target_start_date"].sort_values().diff().dropna().dt.days
        if (gaps < horizon_days).any():
            raise ValueError(f"Overlapping targets for {key}: min gap {int(gaps.min())} < {horizon_days} days")


def check_same_day_split(df: pd.DataFrame) -> None:
    """All categories on the same input_end_date must be in the same split."""
    n = df.groupby("input_end_date")["split"].nunique()
    if (n > 1).any():
        bad = [d.strftime("%Y-%m-%d") for d in n[n > 1].index[:5]]
        raise ValueError(f"Same date appears in different splits, e.g. {bad}")


def load_predictions(path) -> pd.DataFrame:
    """Read one CSV or every *.csv in a folder, then validate."""
    path = Path(path)
    if path.is_dir():
        files = sorted(path.glob("*.csv"))
        if not files:
            raise FileNotFoundError(f"No CSV files in {path}")
        df = pd.concat(
            [pd.read_csv(f, encoding="utf-8-sig", dtype={"category_id": str}) for f in files],
            ignore_index=True,
        )
    else:
        df = pd.read_csv(path, encoding="utf-8-sig", dtype={"category_id": str})
    df = validate_predictions(df)
    check_same_day_split(df)
    check_nonoverlap(df)
    return df


KEY = ["category_id", "target_start_date"]


def _select(preds, split, model, config_name):
    """Rows of one model/config in one split, indexed by (category, target start)."""
    sub = preds[(preds["split"] == split) & (preds["model"] == model)
                & (preds["config_name"] == config_name)]
    if sub.empty:
        raise ValueError(f"No rows for split={split}, model={model}, config={config_name}")
    if sub.duplicated(KEY).any():
        raise ValueError(f"Duplicate (category, target_start_date) rows in {model}/{config_name}")
    return sub.set_index(KEY).sort_index()


def list_entries(preds, include_extensions=True, include_final=True):
    """One entry per (model, config) found in the predictions, required models first."""
    cfgs = preds.groupby("model")["config_name"].unique()
    names = list(REQUIRED_MODELS)
    if include_extensions:
        names += list(EXTENSION_MODELS)
    if include_final:
        names.append(FINAL)
    entries = []
    for m in names:
        if m in cfgs.index:
            for c in sorted(cfgs[m]):
                entries.append({"label": m, "model": m, "config_name": c})
    labels = [e["label"] for e in entries]
    duplicated = sorted({lb for lb in labels if labels.count(lb) > 1})
    if duplicated:
        raise ValueError(f"model(s) with more than one config would collide on the label: {duplicated}")
    return entries


def compare_entries(preds, split, entries, groups=None):
    """Compare models and baselines on the samples they all share.

    groups: optional {category_id: group name}; adds one block of rows per group.
    Besides MAE/RMSE/WAPE it reports the median per-category improvement over
    baseline A and the share of categories that beat it.
    """
    cfgs = preds.groupby("model")["config_name"].unique()
    refs = {"baseline_A": _select(preds, split, BASELINE_A, sorted(cfgs[BASELINE_A])[0])}
    # Config of every row, so an entry is never pooled with a differently
    # configured model behind the same label, and so B is matched on lookback.
    cfg_of = {"baseline_A": sorted(cfgs[BASELINE_A])[0]}
    for c in sorted(cfgs.get(BASELINE_B, [])):
        key = f"B_L{lookback_of(c)}"
        refs[key] = _select(preds, split, BASELINE_B, c)
        cfg_of[key] = c
    parts = {e["label"]: _select(preds, split, e["model"], e["config_name"]) for e in entries}
    cfg_of.update({e["label"]: e["config_name"] for e in entries})

    common = reduce(lambda i, j: i.intersection(j), [f.index for f in [*refs.values(), *parts.values()]])
    if len(common) == 0:
        raise ValueError("No common samples across the compared models")

    subsets = [("all", common)]
    if groups:
        g = np.array([groups.get(str(c), "unknown") for c in common.get_level_values("category_id")])
        subsets += [(name, common[g == name]) for name in sorted(set(g))]

    rows = []
    for gname, idx in subsets:
        base_mae = summarize(refs["baseline_A"].loc[idx, "y_true"], refs["baseline_A"].loc[idx, "y_pred"])["mae"]
        for label, frame in {**refs, **parts}.items():
            f = frame.loc[idx]
            s = summarize(f["y_true"], f["y_pred"])
            row = {"group": gname, "label": label, "config_name": cfg_of.get(label, ""),
                   "n_samples": s["n"], "mae": s["mae"], "rmse": s["rmse"], "wape": s["wape"]}
            # Reference rows carry no improvement against themselves; B is matched
            # to the row's own lookback, so a lookback-14 arm is never scored
            # against the one-week baseline.
            is_reference = label == "baseline_A" or label.startswith("B_L")
            if is_reference:
                row.update({"improve_vs_A": np.nan, "improve_vs_B": np.nan, "avg_rel_improve_vs_A": np.nan,
                            "median_cat_improve_vs_A": np.nan, "share_cats_beating_A": np.nan})
            else:
                row["improve_vs_A"] = improvement_from_mae(s["mae"], base_mae)
                bframe = refs.get(f"B_L{lookback_of(cfg_of.get(label, ''))}")
                if bframe is None and lookback_of(cfg_of.get(label, "")) == 7:
                    # Baseline B over one week is baseline A by construction, so at
                    # lookback 7 the two improvement columns must coincide even when
                    # no one-week B file was published.
                    bframe = refs["baseline_A"]
                if bframe is None:
                    row["improve_vs_B"] = np.nan
                else:
                    shared = idx.intersection(bframe.index)
                    b_mae = summarize(bframe.loc[shared, "y_true"], bframe.loc[shared, "y_pred"])["mae"]
                    m_mae = summarize(f.loc[shared, "y_true"], f.loc[shared, "y_pred"])["mae"]
                    row["improve_vs_B"] = improvement_from_mae(m_mae, b_mae)
                cats = f.index.get_level_values("category_id")
                row["avg_rel_improve_vs_A"] = 1 - avg_relative_mae(
                    f["y_true"], f["y_pred"], refs["baseline_A"].loc[idx, "y_pred"], cats)
                row.update(category_beat_summary(f["y_true"], f["y_pred"],
                                                 refs["baseline_A"].loc[idx, "y_pred"], cats, clip=False))
            rows.append(row)
    return pd.DataFrame(rows)


# E1

def e1_model_comparison(preds, split="val", groups=None):
    """E1: baselines vs models, each model with the config M5 provided."""
    return compare_entries(preds, split, list_entries(preds), groups)


EXPERIMENT_BASE = {
    "source": "product_home",
    "candidate": "eligible",
    "lookback": 14,
    "model": "linear",
    "target": "logratio",
    "events": "input",
    "use_behavior": True,
    "use_category": False,
    "shrink": 0.2,
    "seed": 42,
}
ARM_FIT_SCHEME = "rolling"
ENGINE_SPLIT = {"val": "validation", "validation": "validation", "test": "test"}
TABLE_COLS = [
    "arm", "n_available", "n_samples", "mae", "rmse", "wape",
    "mae_baseline_A", "improve_vs_A", "improve_vs_B", "avg_rel_improve_vs_A",
    "median_cat_improve_vs_A", "share_cats_beating_A",
    "delta_mae_vs_reference", "share_cats_better_than_reference",
]


def _engine_split(split):
    if split not in ENGINE_SPLIT:
        raise ValueError(f"Unknown split {split!r}; expected one of {tuple(ENGINE_SPLIT)}")
    return ENGINE_SPLIT[split]


def _experiment_run(split="val", **switches):
    """One controlled training run through M5's engine, restricted to one split."""
    from ..models.train import train_and_predict

    config = {**EXPERIMENT_BASE, "fit_scheme": ARM_FIT_SCHEME, **switches}
    preds = train_and_predict(config)["predictions"]
    return preds[preds["split"] == _engine_split(split)].copy()


def _arm_metrics(df, label):
    """Metric row plus per-category MAE for one arm of an experiment."""
    s = summarize(df["y"], df["y_pred"])
    base_a = summarize(df["y"], df["baseline_last_week"])
    base_b = summarize(df["y"], df["baseline_weekly_average"])
    cid = df["category_id"].astype(str).to_numpy()
    per_cat = (pd.Series(np.abs(df["y"].to_numpy() - df["y_pred"].to_numpy()), index=cid)
               .groupby(level=0).mean())
    row = {
        "arm": label,
        "n_available": int(len(df)),
        "n_samples": s["n"],
        "mae": s["mae"],
        "rmse": s["rmse"],
        "wape": s["wape"],
        "mae_baseline_A": base_a["mae"],
        "improve_vs_A": improvement_from_mae(s["mae"], base_a["mae"]),
        "improve_vs_B": improvement_from_mae(s["mae"], base_b["mae"]),
        "avg_rel_improve_vs_A": 1 - avg_relative_mae(df["y"], df["y_pred"], df["baseline_last_week"], cid),
    }
    row.update(category_beat_summary(df["y"].to_numpy(), df["y_pred"].to_numpy(),
                                     df["baseline_last_week"].to_numpy(), cid, clip=False))
    return row, per_cat


def _table_from_frames(frames, reference=None, available=None):
    """Score every arm on its own frame and add the deltas against one reference arm."""
    rows, per_cat = [], {}
    for label, df in frames.items():
        row, pc = _arm_metrics(df, label)
        if available and label in available:
            row["n_available"] = int(available[label])
        rows.append(row)
        per_cat[label] = pc
    ref = reference if reference is not None else next(iter(frames))
    ref_mae = next(r["mae"] for r in rows if r["arm"] == ref)
    for row in rows:
        row["delta_mae_vs_reference"] = row["mae"] - ref_mae
        row["share_cats_better_than_reference"] = float(
            (per_cat[row["arm"]].reindex(per_cat[ref].index) < per_cat[ref]).mean())
    return pd.DataFrame(rows)[TABLE_COLS]


def _controlled_table(arms, split="val", reference=None):
    frames = {label: _experiment_run(split, **switches) for label, switches in arms.items()}
    return _table_from_frames(frames, reference)


# E2

def e2_behavior_ablation(split="val"):
    """E2: purchase history only vs adding views and cart (control: use_behavior)."""
    return _controlled_table(
        {"purchase_only": {"use_behavior": False},
         "with_behavior": {"use_behavior": True}}, split, "purchase_only")


# E3

def e3_category_ablation(split="val"):
    """E3: without vs with category identity one-hot (control: use_category)."""
    return _controlled_table(
        {"without_category": {"use_category": False},
         "with_category": {"use_category": True}}, split, "without_category")


# E4

def e4_lookback_comparison(split="val", lookbacks=(7, 14, 28)):
    """E4: 7/14/28-day lookback, scored only on samples all three can predict."""
    frames = {f"L{int(lb)}": _experiment_run(split, lookback=int(lb)) for lb in lookbacks}
    available = {lb: len(f) for lb, f in frames.items()}
    common = set.intersection(*[set(zip(f["category_id"].astype(str), f["input_end_date"]))
                                for f in frames.values()])
    frames = {lb: f[[(c, o) in common for c, o in zip(f["category_id"].astype(str), f["input_end_date"])]]
              .reset_index(drop=True) for lb, f in frames.items()}
    return _table_from_frames(frames, f"L{int(next(iter(lookbacks)))}", available)


# E5

def e5_category_errors(preds, split="val", model=FINAL, groups=None):
    """E5: per-category errors of one model, compared with baseline A."""
    cfgs = preds.groupby("model")["config_name"].unique()

    def rows_of(name):
        return preds[(preds["split"] == split) & (preds["model"] == name)
                     & (preds["config_name"] == sorted(cfgs[name])[0])]

    table = per_category_table(rows_of(model), rows_of(BASELINE_A), clip=False, key=KEY)
    if groups:
        table["group"] = table["category_id"].map(groups).fillna("unknown")
    return table


# E7

E7_TARGETS = ("raw", "relative", "logratio")


def e7_relative_target(split="val", targets=E7_TARGETS):
    """E7: absolute target vs relative-scale target (control: target)."""
    frames = {t: _experiment_run(split, target=t) for t in targets}
    return _table_from_frames(frames, targets[0])


def origin_errors(preds, split="val"):
    """Error of each model/baseline at each forecast origin, on shared samples only."""
    cfgs = preds.groupby("model")["config_name"].unique()
    frames = {"baseline_A": _select(preds, split, BASELINE_A, sorted(cfgs[BASELINE_A])[0])}
    for c in sorted(cfgs.get(BASELINE_B, [])):
        frames[f"B_L{lookback_of(c)}"] = _select(preds, split, BASELINE_B, c)
    for e in list_entries(preds, include_extensions=False):
        frames[e["label"]] = _select(preds, split, e["model"], e["config_name"])

    common = reduce(lambda i, j: i.intersection(j), [f.index for f in frames.values()])
    parts = []
    for label, f in frames.items():
        po = per_origin_errors(f.loc[common].reset_index(), clip=False)
        po.insert(0, "model", label)
        parts.append(po)
    return pd.concat(parts, ignore_index=True)


def origin_spread(preds, split="val"):
    """Spread of per-origin MAE/WAPE for each model, plus the share of origins beating baseline A."""
    oe = origin_errors(preds, split)
    base = oe[oe["model"] == "baseline_A"].set_index("origin")["mae"]
    rows = []
    for name, g in oe.groupby("model", sort=False):
        s_mae, s_wape = spread_summary(g["mae"]), spread_summary(g["wape"])
        row = {"model": name, "n_origins": s_mae["n"]}
        row.update({f"mae_{k}": v for k, v in s_mae.items() if k != "n"})
        row.update({f"wape_{k}": v for k, v in s_wape.items() if k != "n"})
        if name != "baseline_A":
            mm = g.set_index("origin")["mae"]
            row["share_origins_better_than_A"] = float((mm < base.reindex(mm.index)).mean())
        rows.append(row)
    return pd.DataFrame(rows)


# Error analysis
#
# 13.3 item 3 asks for the error split by category, by weekday and by size.
# E5 covers the category view. The two builders below cover the other two and
# write error_by_weekday.csv / error_by_size.csv.

SIZE_EDGES = (0, 1, 10, 100, 1000, float("inf"))
SIZE_LABELS = ("<1", "1-10", "10-100", "100-1k", ">=1k")


def _paired_errors(preds, split, model):
    """Model and baseline A errors side by side, one row per shared sample."""
    cfgs = preds.groupby("model")["config_name"].unique()
    for name in (model, BASELINE_A):
        if name not in cfgs.index:
            raise ValueError(f"predictions need {name!r}; found {sorted(cfgs.index)}")
    ours = _select(preds, split, model, sorted(cfgs[model])[0])
    base = _select(preds, split, BASELINE_A, sorted(cfgs[BASELINE_A])[0])
    common = ours.index.intersection(base.index)
    if len(common) == 0:
        raise ValueError(f"no common samples between {model!r} and {BASELINE_A!r}")
    ours = ours.loc[common]
    return pd.DataFrame({
        "category_id": common.get_level_values("category_id"),
        "target_start_date": common.get_level_values("target_start_date"),
        "y": ours["y_true"].to_numpy(dtype=float),
        "y_pred": ours["y_pred"].to_numpy(dtype=float),
        "y_base": base.loc[common, "y_pred"].to_numpy(dtype=float),
    })


def _grouped_errors(paired, key):
    """MAE/WAPE per level of `key`, plus how the model compares with baseline A."""
    rows = []
    for name, g in paired.groupby(key, sort=True, observed=True):
        s = summarize(g["y"], g["y_pred"])
        b = summarize(g["y"], g["y_base"])
        cid = g["category_id"].astype(str).to_numpy()
        ours = pd.Series(np.abs(g["y"].to_numpy() - g["y_pred"].to_numpy()), index=cid).groupby(level=0).mean()
        theirs = pd.Series(np.abs(g["y"].to_numpy() - g["y_base"].to_numpy()), index=cid).groupby(level=0).mean()
        rows.append({
            key: name,
            "n_categories": int(ours.size),
            "n_samples": int(s["n"]),
            "total_true": float(g["y"].sum()),
            "mae": s["mae"],
            "wape": s["wape"],
            "mae_baseline_A": b["mae"],
            "improve_vs_A": improvement_from_mae(s["mae"], b["mae"]),
            "share_cats_beating_A": float((ours < theirs.reindex(ours.index)).mean()),
        })
    return pd.DataFrame(rows)


def error_by_weekday(preds, split="val", model=FINAL):
    """Error by the weekday the forecast week starts on (13.3 item 3).

    The window grid forecasts Sunday-start weeks only, so with the current data
    this table holds a single row. It is written generically in case the origin
    grid ever changes, and the single row is itself the finding to report.
    """
    paired = _paired_errors(preds, split, model)
    paired["weekday"] = pd.to_datetime(paired["target_start_date"]).dt.day_name()
    return _grouped_errors(paired, "weekday")


def error_by_size(preds, split="val", model=FINAL, edges=SIZE_EDGES, labels=SIZE_LABELS):
    """Error by category size, bucketed on mean weekly purchases (13.3 item 3)."""
    paired = _paired_errors(preds, split, model)
    level = paired.groupby("category_id")["y"].mean()
    paired = paired.assign(size=pd.cut(level.reindex(paired["category_id"]).to_numpy(),
                                       bins=list(edges), labels=list(labels), right=False))
    return _grouped_errors(paired, "size")


# Prediction interval
#
# 13.3 item 5 (optional): build the band from validation residuals. A quantile
# covers its own sample by construction, so the number worth reporting is the
# leave-one-origin-out coverage: quantiles from six origins, scored on the
# seventh. The test split stays unread until the evaluation protocol is frozen.

INTERVAL_LEVELS = (0.5, 0.8, 0.9, 0.95)


def prediction_interval(preds, split="val", model=FINAL, levels=INTERVAL_LEVELS):
    """Symmetric residual band per nominal level, plus leave-one-origin-out coverage.

    The band itself is the residual quantile of the same rows, so its in-sample
    coverage equals the level by construction; that column would be a tautology
    and is deliberately not returned. Only the held-out coverage is reported, and
    it is NaN when the split has a single origin, since there is nothing to hold out.

    On the test split the band is not rebuilt from test residuals: the quantiles
    come from the validation split. Coverage of the test cells by that validation
    band is not computed here -- leave-one-origin-out does not apply there, so the
    coverage columns are NaN and the table reports the band and its width only.
    That coverage is measured separately by
    ``reports/experiment_logs/m6/test_interval_coverage.py``, which reads the same
    prediction files and writes ``reports/tables/test/prediction_interval_test_coverage.csv``.
    """
    cfgs = preds.groupby("model")["config_name"].unique()
    if model not in cfgs.index:
        raise ValueError(f"predictions need {model!r}; found {sorted(cfgs.index)}")
    frame = _select(preds, split, model, sorted(cfgs[model])[0]).reset_index()
    y = frame["y_true"].to_numpy(dtype=float)
    pred = frame["y_pred"].to_numpy(dtype=float)
    resid = np.abs(y - pred)
    origins = frame["target_start_date"].to_numpy()
    uniq = pd.unique(origins)

    if split == "test":
        held = _select(preds, "val", model, sorted(cfgs[model])[0]).reset_index()
        band_resid = np.abs(held["y_true"].to_numpy(dtype=float) - held["y_pred"].to_numpy(dtype=float))
    else:
        band_resid = resid

    rows = []
    for level in levels:
        band = float(np.quantile(band_resid, level))
        lower, upper = np.clip(pred - band, 0, None), pred + band
        loo = []
        if split != "test" and len(uniq) > 1:
            for origin in uniq:
                h = origins == origin
                band_out = float(np.quantile(band_resid[~h], level))
                loo.append(float((resid[h] <= band_out).mean()))
        rows.append({
            "level": float(level),
            "band": band,
            "coverage_loo_mean": float(np.mean(loo)) if loo else float("nan"),
            "coverage_loo_min": float(np.min(loo)) if loo else float("nan"),
            "coverage_loo_max": float(np.max(loo)) if loo else float("nan"),
            "mean_width": float(np.mean(upper - lower)),
            "n_samples": int(len(y)),
            "n_origins": int(len(uniq)),
        })
    return pd.DataFrame(rows)


# Decision tree rules
#
# 13.3 item 4 asks for permutation importance on three models and the rules of
# the decision tree. The engine fits the tree on log1p(count features), so a
# threshold read off tree_.threshold lives in log1p space and is turned back with
# expm1 before it is printed; the leaf value is a logratio, so exp(value) is the
# multiplier applied to (1 + last week).


def _unwrap_tree(fitted, feature_cols):
    """Raw sklearn tree, the feature order it was fitted on, and the log1p'ed columns.

    ColumnTransformer emits the log1p block first and the untouched columns after
    it, so the tree's feature index is not the order of feature_cols.
    """
    obj = getattr(fitted, "regressor_", fitted)
    names, logs = list(feature_cols), ()
    if hasattr(obj, "named_steps") and "log_counts" in obj.named_steps:
        counts = obj.named_steps["log_counts"]
        logs = tuple(str(c) for c in counts.transformers_[0][2])
        names = list(logs) + [c for c in feature_cols if c not in set(logs)]
        obj = obj.named_steps["model"]
    return obj, names, logs


def _leaf_paths(tree):
    """(leaf node, [(feature index, operator, threshold), ...]) for every leaf."""
    nodes = tree.tree_
    out, stack = [], [(0, [])]
    while stack:
        node, conds = stack.pop()
        left, right = nodes.children_left[node], nodes.children_right[node]
        if left == right:
            out.append((node, conds))
            continue
        feature, threshold = int(nodes.feature[node]), float(nodes.threshold[node])
        stack.append((int(left), conds + [(feature, "<=", threshold)]))
        stack.append((int(right), conds + [(feature, ">", threshold)]))
    return out


def _fmt_threshold(feature, value, log_features):
    if feature in log_features:
        value = float(np.expm1(value))
    return f"{value:.3f}" if abs(value) < 1000 else f"{value:.0f}"


def _rules_from_tree(tree, names=None, log_features=(), max_rules=12):
    """Most populated leaves of a fitted regression tree, as readable rules."""
    logs = set(log_features)
    total = float(tree.tree_.n_node_samples[0])
    rows = []
    for node, conds in _leaf_paths(tree):
        parts = []
        for feature, op, threshold in conds:
            name = names[feature] if names else f"x{feature}"
            parts.append(f"{name} {op} {_fmt_threshold(name, threshold, logs)}")
        value = float(tree.tree_.value[node].ravel()[0])
        rows.append({
            "rule": " and ".join(parts) if parts else "(root)",
            "depth": len(conds),
            "n_train": int(tree.tree_.n_node_samples[node]),
            "share_train": float(tree.tree_.n_node_samples[node]) / total,
            "leaf_logratio": value,
            "multiplier": float(np.exp(value)),
        })
    table = pd.DataFrame(rows).sort_values("n_train", ascending=False).head(int(max_rules))
    return table.reset_index(drop=True)


def tree_rules(model="tree", max_rules=12):
    """Fit the tree arm through M5's engine and return its rules plus a small header.

    The tree is fitted on training windows only, so there is no split argument:
    the rules describe what the model learned, not how it scored.
    """
    from ..models.train import train_and_predict

    res = train_and_predict({**EXPERIMENT_BASE, "model": model, "target": "logratio", "shrink": None})
    tree, names, logs = _unwrap_tree(res["model"], res["data"]["feature_cols"])
    if int(tree.n_features_in_) != len(names):
        raise ValueError(f"tree expects {tree.n_features_in_} features but {len(names)} names were built")
    return _rules_from_tree(tree, names, logs, max_rules), {
        "n_train": int(res["n_train"]),
        "n_leaves": int(tree.get_n_leaves()),
        "max_depth": int(tree.get_depth()),
        "n_features": int(tree.n_features_in_),
    }


def format_tree_rules(rules, meta):
    """Plain-text version of the rule table, for the report appendix."""
    lines = [
        "Decision tree rules (fitted on training windows, target = logratio)",
        f"training windows {meta.get('n_train', '?')}; leaves {meta.get('n_leaves', '?')}; "
        f"depth {meta.get('max_depth', '?')}; features {meta.get('n_features', '?')}",
        "",
        "(1 + forecast) = (1 + last week) x multiplier, so 1.05 means +5% over last week.",
        "Count features are split in log1p space; thresholds below are in original units.",
        "",
    ]
    for i, row in rules.reset_index(drop=True).iterrows():
        lines.append(f"{i + 1:2d}. IF {row['rule']}")
        lines.append(f"    THEN (1 + forecast) = (1 + last week) x {row['multiplier']:.2f}"
                     f"   [logratio {row['leaf_logratio']:+.3f}]")
        lines.append(f"    {row['n_train']} training windows ({row['share_train']:.1%}), "
                     f"depth {row['depth']}")
    return "\n".join(lines) + "\n"


# Explain
#
# 4.9 asks for permutation importance on the three course models (KNN has no
# built-in importance). The numbers say which features matter for the forecast;
# they do not say why purchases moved.

EXPLAIN_MODELS = ("knn", "tree", "rf")


def permutation_importance(split="val", models=EXPLAIN_MODELS, repeats=1, seed=42, sample=None):
    """MAE increase per feature when its values are shuffled, on one split.

    sample: cap on evaluation rows, drawn once with `seed`. Only needed for slow
    predictors (KNN); the delta_share column stays comparable across models.
    """
    from ..models.train import train_and_predict

    out = []
    for name in models:
        res = train_and_predict({**EXPERIMENT_BASE, "model": name, "shrink": None})
        model, data = res["model"], res["data"]
        cols = data["feature_cols"]
        rows = [data["rows"][i] for i in data["parts"][_engine_split(split)]]
        X = pd.DataFrame([{c: float(r[c]) for c in cols} for r in rows], columns=cols)
        y = np.asarray([float(r["y"]) for r in rows])
        rng = np.random.default_rng(seed)
        if sample and len(y) > int(sample):
            keep = np.sort(rng.choice(len(y), size=int(sample), replace=False))
            X, y = X.iloc[keep].reset_index(drop=True), y[keep]
        base = float(np.mean(np.abs(np.clip(model.predict(X), 0, None) - y)))
        rng = np.random.default_rng(seed)
        for feat in cols:
            deltas = []
            for _ in range(int(repeats)):
                shuffled = X.copy()
                shuffled[feat] = rng.permutation(shuffled[feat].to_numpy())
                mae_s = float(np.mean(np.abs(np.clip(model.predict(shuffled), 0, None) - y)))
                deltas.append(mae_s - base)
            delta = float(np.mean(deltas))
            out.append({"model": name, "feature": feat, "n_samples": int(len(y)),
                        "base_mae": base, "delta_mae": delta,
                        "delta_share": delta / base if base else np.nan,
                        "n_repeats": int(repeats)})
    return pd.DataFrame(out).sort_values(["model", "delta_mae"], ascending=[True, False]).reset_index(drop=True)


# Dispatcher

EXPERIMENT_NAMES = ("E1", "E2", "E3", "E4", "E5", "E7")


def _preds_from(config):
    """Prediction table for the file-reading experiments (E1, E5)."""
    if config.get("predictions") is not None:
        return config["predictions"]
    if config.get("predictions_path"):
        return load_predictions(config["predictions_path"])
    raise ValueError("run_experiment needs config['predictions'] or config['predictions_path']")


def run_experiment(name, config=None):
    """Entry point from 7.10: one experiment name in, one result table out.

    E1/E5 read M5's prediction files; E2/E3/E4/E7 train through M5's engine.
    E6 (tuning) is M5's and is deliberately not implemented here.
    """
    cfg = dict(config or {})
    key = str(name).upper()
    split = cfg.get("split", "val")
    groups = cfg.get("groups")
    if key == "E1":
        return e1_model_comparison(_preds_from(cfg), split, groups)
    if key == "E2":
        return e2_behavior_ablation(split)
    if key == "E3":
        return e3_category_ablation(split)
    if key == "E4":
        return e4_lookback_comparison(split, tuple(cfg.get("lookbacks", (7, 14, 28))))
    if key == "E5":
        return e5_category_errors(_preds_from(cfg), split, cfg.get("model", FINAL), groups)
    if key == "E7":
        return e7_relative_target(split, tuple(cfg.get("targets", E7_TARGETS)))
    raise ValueError(f"Unknown experiment {name!r}; expected one of {EXPERIMENT_NAMES}")