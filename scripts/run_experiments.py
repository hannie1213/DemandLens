#!/usr/bin/env python3
"""run_experiments.py - M6: step 5 of 7.13, build the E1-E5/E7 result tables.

E1 and E5 read the prediction files M5 already wrote. E2, E3, E4 and E7 train
each arm through M5's engine (see ablation.EXPERIMENT_BASE), refitting before
every validation origin as the model selection does (ablation.ARM_FIT_SCHEME), so
a full run takes about five minutes on validation and twelve on test. E6 (tuning)
belongs to M5; its table is never touched here.

A full run also writes the error-analysis tables of 13.3 items 3 and 5
(error_by_weekday.csv, error_by_size.csv, prediction_interval.csv); --only
leaves them alone.

    python scripts/run_experiments.py                  # validation tables
    python scripts/run_experiments.py --split test      # final tables + models/metrics.json
    python scripts/run_experiments.py --only E1,E5      # subset

A test run writes its tables to reports/tables/test so the validation tables the
report cites are never overwritten, and it stops immediately when
models/metrics.json already exists: the frozen evaluation happens once.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from demandlens.evaluation.ablation import (  # noqa: E402
    FINAL,
    error_by_size,
    error_by_weekday,
    load_category_groups,
    load_predictions,
    origin_spread,
    prediction_interval,
    run_experiment,
)

TABLES = {
    "E1": "e1_model_comparison.csv",
    "E2": "e2_behavior_ablation.csv",
    "E3": "e3_category_ablation.csv",
    "E4": "e4_lookback_comparison.csv",
    "E5": "e5_category_errors.csv",
    "E7": "e7_relative_target.csv",
}
# 13.3 items 3 and 5: the error split by weekday and by category size, plus the
# residual prediction bands. Read-only on the prediction files, no training, so
# they are not E-numbered experiments and --only does not touch them.
ERROR_TABLES = {
    "error_by_weekday.csv": error_by_weekday,
    "error_by_size.csv": error_by_size,
    "origin_spread.csv": origin_spread,
    "prediction_interval.csv": prediction_interval,
}
METRIC_KEYS = ("mae", "rmse", "wape", "improve_vs_A", "avg_rel_improve_vs_A", "share_cats_beating_A")


def _clean(value):
    return None if pd.isna(value) else round(float(value), 4)


def _metrics_payload(split, tables, n_categories):
    """What the Model Insights page needs, all read from the tables above."""
    out = {
        "split": split,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": "test-split evaluation; the test weeks were scored more than once during development "
                "(change log in docs/evaluation_protocol.md)",
        "n_categories": int(n_categories),
    }

    e1 = tables["E1"]
    blocks = {}
    for group in ("all", "seen", "held_out"):
        rows = e1[e1["group"] == group]
        entry = {}
        for label in ("baseline_A", FINAL):
            hit = rows[rows["label"] == label]
            if not hit.empty:
                entry[label] = {k: _clean(hit.iloc[0][k]) for k in METRIC_KEYS}
        if entry:
            blocks[group] = entry
    out["model_comparison"] = blocks

    ablation = {}
    for name in ("E2", "E3", "E7"):
        if name not in tables:
            continue
        t = tables[name]
        ref, arm = t.iloc[0], t.iloc[-1]
        ablation[name] = {
            "reference": ref["arm"],
            "arm": arm["arm"],
            "delta_mae": _clean(arm["mae"] - ref["mae"]),
            "improve_vs_A": _clean(arm["improve_vs_A"]),
            "avg_rel_improve_vs_A": _clean(arm["avg_rel_improve_vs_A"]),
            "share_cats_better_than_reference": _clean(arm["share_cats_better_than_reference"]),
        }
    if "E4" in tables:
        t = tables["E4"].sort_values("arm")
        ablation["E4"] = {
            "mae_by_lookback": {r["arm"]: _clean(r["mae"]) for _, r in t.iterrows()},
            "n_common_samples": int(t["n_samples"].iloc[0]),
            "note": "lookback was fixed on validation; this table only reports test MAE per arm",
        }
    out["ablation"] = ablation

    e5 = tables.get("E5")
    if e5 is not None and len(e5):
        worst = e5.sort_values("mae", ascending=False).head(5)
        out["error_concentration"] = {
            "top_categories": [
                {"category_id": r["category_id"], "mae": _clean(r["mae"]),
                 "error_share": _clean(r["error_share"])}
                for _, r in worst.iterrows()
            ]
        }

    out["tables"] = {name: TABLES[name] for name in tables}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="val", choices=("val", "test"))
    ap.add_argument("--only", default=None, help="comma-separated experiment names, e.g. E1,E5")
    ap.add_argument("--predictions", default=str(ROOT / "reports" / "predictions"))
    ap.add_argument("--out-dir", default=None,
                    help="default: reports/tables for val, reports/tables/test for test")
    ap.add_argument("--overwrite", action="store_true", help="allow rewriting models/metrics.json")
    args = ap.parse_args()

    # The frozen test run happens once. Check it before any table is built, so a
    # second invocation cannot re-score the test split and overwrite the saved
    # tables on its way to finding out that metrics.json already exists.
    metrics_path = ROOT / "models" / "metrics.json"
    if args.split == "test" and metrics_path.exists() and not args.overwrite:
        print(f"metrics.json already exists at {metrics_path}; the frozen test evaluation was "
              "already run. Nothing was computed (pass --overwrite only if the protocol really "
              "changed).", flush=True)
        return 0

    names = list(TABLES)
    if args.only:
        # A partial test run would score the test split without ever writing
        # metrics.json, so it could be repeated and the "evaluated once" rule
        # would have nothing to enforce it.
        if args.split == "test":
            raise SystemExit("--split test must run every experiment once; --only is not allowed "
                             "there, otherwise the test split can be scored repeatedly without "
                             "metrics.json ever existing.")
        names = [n.strip().upper() for n in args.only.split(",") if n.strip()]
        unknown = [n for n in names if n not in TABLES]
        if unknown:
            raise SystemExit(f"unknown experiment(s): {unknown}; expected {list(TABLES)}")

    # Test tables must not overwrite the validation tables that the report cites.
    out_dir = Path(args.out_dir) if args.out_dir else (
        ROOT / "reports" / "tables" / "test" if args.split == "test" else ROOT / "reports" / "tables")
    out_dir.mkdir(parents=True, exist_ok=True)

    t_all = time.time()
    preds = load_predictions(args.predictions)
    split_path = ROOT / "config" / "category_split_product_home.json"
    groups = load_category_groups(split_path) if split_path.exists() else None

    tables = {}
    for name in names:
        t0 = time.time()
        table = run_experiment(name, {"predictions": preds, "split": args.split, "groups": groups})
        path = out_dir / TABLES[name]
        table.to_csv(path, index=False, float_format="%.4f")
        tables[name] = table
        print(f"{name} -> {path.name}: {len(table)} rows, {len(table.columns)} cols, "
              f"{round(time.time() - t0, 1)}s", flush=True)

    if not args.only:
        for filename, builder in ERROR_TABLES.items():
            t0 = time.time()
            table = builder(preds, args.split)
            table.to_csv(out_dir / filename, index=False, float_format="%.4f")
            print(f"error -> {filename}: {len(table)} rows, {round(time.time() - t0, 1)}s", flush=True)

    if args.split != "test":
        print(f"\n{len(tables)} table(s) written for split=val to {out_dir}; models/metrics.json "
              "is only written on the frozen test run (--split test).", flush=True)
        print(f"total {round(time.time() - t_all, 1)}s", flush=True)
        return 0

    missing = [n for n in TABLES if n not in tables]
    if missing:
        print(f"\nskip models/metrics.json: run for all experiments first (missing {missing})", flush=True)
        return 0

    if metrics_path.exists() and not args.overwrite:
        print(f"\nmetrics.json already exists at {metrics_path}; refusing to overwrite the frozen "
              "final evaluation (pass --overwrite only if the protocol really changed).", flush=True)
        return 0

    payload = _metrics_payload(args.split, tables, preds["category_id"].nunique())
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\nmetrics.json written: {metrics_path}", flush=True)
    print(f"total {round(time.time() - t_all, 1)}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
