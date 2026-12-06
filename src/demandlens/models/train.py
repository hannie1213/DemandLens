import itertools
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from ..data.quality import day_range, parse_day, read_daily
from ..evaluation.splits import split_by_time
from ..features.build_features import build_features, feature_columns
from ..features.events import EVENT_SETS, add_event_features, detect_site_events, impute_outage_purchases
from ..features.windows import make_windows
from .baselines import all_baselines
from .registry import DEFAULT_PARAMS, get_model

PROJECT_ROOT = Path(__file__).resolve().parents[3]
EVAL_PARTITIONS = ("validation", "test")
PRODUCT_HOME = "product_home"
FIT_SCHEMES = ("once", "rolling")
META_COLUMNS = [
    "sample_id",
    "category_id",
    "input_start_date",
    "input_end_date",
    "target_start_date",
    "target_end_date",
]


def load_project_config(path=None):
    path = Path(path) if path else PROJECT_ROOT / "config" / "config.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8-sig"))


def load_product_home_config(path=None, root=PROJECT_ROOT):
    path = Path(path) if path else Path(root) / "config" / "product_home.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _resolve(config):
    project = config.get("project") or load_project_config(config.get("config_path"))
    source = config.get("source", "multi_store")
    if source == PRODUCT_HOME:
        default_candidate = "eligible"
    else:
        default_candidate = project["m3"]["sources"][source]["default_count"]
    events = config.get("events", "none")
    if events not in EVENT_SETS:
        raise ValueError(f"Unknown events {events!r}; expected one of {tuple(EVENT_SETS)}")
    fit_scheme = config.get("fit_scheme", "once")
    if fit_scheme not in FIT_SCHEMES:
        raise ValueError(f"Unknown fit_scheme {fit_scheme!r}; expected one of {FIT_SCHEMES}")
    return {
        "project": project,
        "root": Path(config.get("root", PROJECT_ROOT)),
        "source": source,
        "candidate": str(config.get("candidate", default_candidate)),
        "lookback": int(config.get("lookback", 14)),
        "model": config.get("model", "rf"),
        "params": dict(config.get("params") or {}),
        "use_behavior": bool(config.get("use_behavior", True)),
        "use_category": bool(config.get("use_category", source != PRODUCT_HOME)),
        "target": config.get("target", "raw"),
        "seed": int(config.get("seed", project.get("seed", 42))),
        "fit_scope": config.get("fit_scope", "train"),
        "fit_scheme": fit_scheme,
        "events": events,
        "shrink": config.get("shrink"),
        "product_home_config": config.get("product_home_config"),
        "output": config.get("output"),
    }


def load_candidate(cfg):
    if cfg["source"] == PRODUCT_HOME:
        return load_product_home(cfg)
    project = cfg["project"]
    src = project["m3"]["sources"][cfg["source"]]
    variant = src["variants"][cfg["candidate"]]
    if not variant.get("output"):
        raise ValueError("Candidate has no published daily table")
    daily = read_daily(cfg["root"] / project["paths"]["processed_dir"] / variant["output"])
    task = project["task"]
    windows, _ = make_windows(daily, cfg["lookback"], task["horizon_days"], task["step_days"])
    feature_config = {
        "daily_rows": daily,
        "category_ids": [str(c) for c in variant["selected_ids"]],
        "holidays": project.get("calendar", {}).get("holidays", []) or [],
    }
    rows = build_features(windows, feature_config, cfg["use_behavior"], cfg["use_category"])
    cols = feature_columns(feature_config, cfg["use_behavior"], cfg["use_category"])
    split = src["split"]
    parts = split_by_time([dict(r, dataset=split["dataset"]) for r in rows], split)
    return {
        "rows": rows,
        "feature_cols": cols,
        "parts": parts,
        "daily": daily,
        "feature_config": feature_config,
        "split": split,
    }


def load_product_home(cfg):
    root = cfg["root"]
    ph = load_product_home_config(cfg["product_home_config"], root)
    category_split = json.loads((root / ph["outputs"]["split"]).read_text(encoding="utf-8"))
    groups = {"eligible": category_split["eligible"], "20": category_split["g20"], "10": category_split["g10"]}
    if cfg["candidate"] not in groups:
        raise ValueError(f"Unknown product_home candidate {cfg['candidate']!r}; expected one of {tuple(groups)}")
    ids = set(groups[cfg["candidate"]])
    seen = sorted(ids & set(category_split["seen"]), key=int)
    held = sorted(ids & set(category_split["held_out"]), key=int)

    eligible = set(category_split["eligible"])
    raw = [r for r in read_daily(root / ph["outputs"]["daily"]) if r["category_id"] in eligible]
    site = detect_site_events(raw)
    events = {"promo_days": site["promo_days"], "season_days": [], "outage_days": site["outage_days"]}
    daily = impute_outage_purchases([r for r in raw if r["category_id"] in ids], events["outage_days"])

    m = ph["modelling"]
    windows, _ = make_windows(daily, cfg["lookback"], int(m["horizon_days"]), 1)
    feature_config = {
        "daily_rows": daily,
        "category_ids": seen if cfg["use_category"] else [],
        "holidays": [],
    }
    rows = build_features(windows, feature_config, cfg["use_behavior"], cfg["use_category"])
    rows = add_event_features(rows, events)
    cols = feature_columns(feature_config, cfg["use_behavior"], cfg["use_category"]) + EVENT_SETS[cfg["events"]]

    split = {
        "val_origin_start": m["cv_origins_start"],
        "test_origin_start": m["test_origins"][0],
        "test_origin_end": m["test_origins"][-1],
        "data_end": ph["eligibility"]["end"],
        "horizon_days": int(m["horizon_days"]),
        "eval_step_days": 7,
        "dataset": PRODUCT_HOME,
        "require_dataset_metadata": True,
    }
    parts = split_by_time([dict(r, dataset=PRODUCT_HOME) for r in rows], split)
    outage = set(events["outage_days"])

    def touches_outage(r):
        start, end = parse_day(r["target_start_date"]), parse_day(r["target_end_date"])
        return any(day in outage for day in day_range(start.isoformat(), end.isoformat()))

    target_outage = {i for i, r in enumerate(rows) if touches_outage(r)}
    for part in ("train", "validation"):
        dropped = [i for i in parts[part] if i in target_outage]
        parts[part] = [i for i in parts[part] if i not in target_outage]
        parts["excluded"] += dropped
    return {
        "rows": rows,
        "feature_cols": cols,
        "parts": parts,
        "daily": daily,
        "feature_config": feature_config,
        "split": split,
        "events": events,
        "train_categories": seen,
        "held_out_categories": held,
        "target_outage": target_outage,
    }


def fit_indices(data, scope):
    if scope == "train":
        idx = list(data["parts"]["train"])
    elif scope == "pre_test":
        first_test = parse_day(data["split"]["test_origin_start"])
        excluded = set(data["parts"].get("excluded", [])) if data.get("train_categories") is not None else set()
        idx = [i for i, r in enumerate(data["rows"])
               if parse_day(r["target_end_date"]) < first_test and i not in excluded]
    else:
        raise ValueError(f"Unknown fit_scope {scope!r}")
    if data.get("train_categories") is not None:
        allowed = set(data["train_categories"])
        idx = [i for i in idx if data["rows"][i]["category_id"] in allowed]
    return idx


def rolling_fit_indices(data, cutoff):
    cutoff = parse_day(cutoff).isoformat()
    skip = data.get("target_outage", set())
    idx = [i for i, r in enumerate(data["rows"]) if r["target_end_date"] < cutoff and i not in skip]
    if data.get("train_categories") is not None:
        allowed = set(data["train_categories"])
        idx = [i for i in idx if data["rows"][i]["category_id"] in allowed]
    return idx


def frame(rows, cols):
    return pd.DataFrame([{c: float(r[c]) for c in cols} for r in rows], columns=cols)


def _fit(cfg, data, idx, scope):
    if not idx:
        raise ValueError(f"No training windows for lookback={cfg['lookback']} under {scope}")
    rows = [data["rows"][i] for i in idx]
    model = get_model(cfg["model"], cfg["params"], data["feature_cols"], cfg["target"], cfg["seed"], shrink=cfg["shrink"])
    model.fit(frame(rows, data["feature_cols"]), np.asarray([float(r["y"]) for r in rows]))
    return model, rows


def fit_model(cfg, data):
    return _fit(cfg, data, fit_indices(data, cfg["fit_scope"]), f"fit_scope={cfg['fit_scope']}")


def predict_rows(model, rows, cols):
    if not rows:
        return np.asarray([], dtype=float)
    return np.clip(model.predict(frame(rows, cols)), 0, None)


def rolling_predictions(cfg, data, partitions=EVAL_PARTITIONS):
    rows = data["rows"]
    batches = []
    if "validation" in partitions:
        by_origin = defaultdict(list)
        for i in data["parts"]["validation"]:
            by_origin[rows[i]["input_end_date"]].append(i)
        batches += sorted(by_origin.items())
    if "test" in partitions and data["parts"]["test"]:
        batches.append((data["split"]["test_origin_start"], list(data["parts"]["test"])))
    pred, fits = {}, []
    for cutoff, idx in batches:
        model, fit_rows = _fit(cfg, data, rolling_fit_indices(data, cutoff), f"rolling cutoff {cutoff}")
        pred.update(zip(idx, predict_rows(model, [rows[i] for i in idx], data["feature_cols"])))
        fits.append({
            "cutoff": cutoff,
            "n_train": len(fit_rows),
            "last_target_end": max(r["target_end_date"] for r in fit_rows),
            "model": model,
        })
    order = [i for part in partitions for i in data["parts"][part]]
    return np.asarray([pred[i] for i in order], dtype=float), fits


def baseline_frame(cfg, data, partitions=EVAL_PARTITIONS):
    out = []
    for part in partitions:
        rows = [data["rows"][i] for i in data["parts"][part]]
        if not rows:
            continue
        base = all_baselines(rows, data["daily"])
        df = pd.DataFrame([{c: r[c] for c in META_COLUMNS} for r in rows])
        df.insert(0, "split", part)
        df["y"] = [float(r["y"]) for r in rows]
        df["baseline_last_week"] = base["last_week"]
        df["baseline_weekly_average"] = base["weekly_average"]
        out.append(df)
    df = pd.concat(out, ignore_index=True)
    df.insert(0, "lookback", cfg["lookback"])
    df.insert(0, "candidate", int(cfg["candidate"]) if cfg["candidate"].isdigit() else cfg["candidate"])
    if data.get("held_out_categories") is not None:
        df["held_out"] = df["category_id"].astype(str).isin(set(data["held_out_categories"]))
    return df


def _run_tag(cfg):
    features = ("b" if cfg["use_behavior"] else "") + ("c" if cfg["use_category"] else "")
    return f"{features or 'p'}_{cfg['target']}"


def train_and_predict(config):
    cfg = _resolve(config)
    data = config.get("data") or load_candidate(cfg)
    df = baseline_frame(cfg, data)
    if cfg["fit_scheme"] == "rolling":
        y_pred, fits = rolling_predictions(cfg, data)
        model, n_train = fits[-1]["model"], fits[-1]["n_train"]
    else:
        model, fit_rows = fit_model(cfg, data)
        eval_rows = [data["rows"][i] for part in EVAL_PARTITIONS for i in data["parts"][part]]
        y_pred = predict_rows(model, eval_rows, data["feature_cols"])
        n_train = len(fit_rows)
        fits = [{"cutoff": None, "n_train": n_train,
                 "last_target_end": max(r["target_end_date"] for r in fit_rows), "model": model}]
    df.insert(2, "model", cfg["model"])
    df.insert(3, "params", yaml.safe_dump(cfg["params"] or DEFAULT_PARAMS.get(cfg["model"], {}), default_flow_style=True).strip())
    df.insert(4, "features", _run_tag(cfg).split("_")[0])
    df.insert(5, "target", cfg["target"])
    if cfg["source"] == PRODUCT_HOME:
        df.insert(6, "events", cfg["events"])
        df.insert(7, "shrink", cfg["shrink"] if cfg["shrink"] is not None else 1.0)
    df["y_pred"] = y_pred
    if cfg["output"]:
        out = Path(cfg["output"])
        out.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out, index=False, float_format="%.4f")
    return {"predictions": df, "model": model, "n_train": n_train, "fits": fits, "data": data, "config": cfg}


def baselines_only(config):
    cfg = _resolve(config)
    data = config.get("data") or load_candidate(cfg)
    df = baseline_frame(cfg, data)
    if cfg["output"]:
        out = Path(cfg["output"])
        out.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out, index=False, float_format="%.4f")
    return {"predictions": df, "data": data, "config": cfg}


def grid(param_grid):
    keys = sorted(param_grid)
    for values in itertools.product(*(param_grid[k] for k in keys)):
        yield dict(zip(keys, values))
