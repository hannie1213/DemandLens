from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_models as rm

P = rm.CFG["production"]
L, MODEL, TARGET, EVENTS = int(P["lookback"]), P["model"], P["target"], P["events"]
W_NORMAL, W_PROMO, MIN_DAYS = float(P["shrink_weight"]), float(P["promo_shrink_weight"]), int(P["promo_week_min_days"])
PROMO = pd.to_datetime(sorted(rm.EVENTS["promo_days"]))


def promo_counts(origin):
    o = pd.Timestamp(origin)
    target = int(((PROMO > o) & (PROMO <= o + pd.Timedelta(days=rm.HORIZON))).sum())
    last7 = int(((PROMO > o - pd.Timedelta(days=7)) & (PROMO <= o)).sum())
    return target, last7


def week_type(origin):
    target, last7 = promo_counts(origin)
    return "promo" if target >= MIN_DAYS or last7 >= MIN_DAYS else "normal"


def blend(df, weights):
    return np.clip(df["A"] + weights * (df["y_pred"] - df["A"]), 0, None)


def predictions(lookback, model, target, events, params):
    cv = rm.run_cv(lookback, model, target, events, params)
    cv["split"] = "validation"
    test = rm.run_test(lookback, model, target, events, params)
    test["split"] = "test"
    return pd.concat([cv, test], ignore_index=True)


def backtest():
    card = json.loads((rm.ROOT / rm.MCFG["model_path"]).with_name("model_card.json").read_text(encoding="utf-8"))
    final = predictions(int(card["lookback_days"]), card["model"], card["target"], card["selection"]["cv"]["events"], card["params"])
    final["final"] = blend(final, float(card["shrink_weight"]))
    prod = predictions(L, MODEL, TARGET, EVENTS, {})
    prod["week_type"] = prod["input_end_date"].map(week_type)
    prod["production"] = blend(prod, np.where(prod["week_type"] == "promo", W_PROMO, W_NORMAL))
    key = ["category_id", "input_end_date"]
    df = prod.merge(final[key + ["final"]], on=key)
    df["group"] = np.where(df["category_id"].isin(rm.seen), "seen", "held_out")
    rows = []
    for (group, origin), g in df.groupby(["group", "input_end_date"]):
        target, last7 = promo_counts(origin)
        a = float((g["y"] - g["A"]).abs().sum())
        rows.append({
            "group": group,
            "split": g["split"].iloc[0],
            "origin": origin,
            "target_start": (pd.Timestamp(origin) + pd.Timedelta(days=1)).date().isoformat(),
            "target_promo_days": target,
            "input_promo_days_last7": last7,
            "week_type": week_type(origin),
            "n_categories": len(g),
            "error_A_total": a,
            "final_error_ratio": float((g["y"] - g["final"]).abs().sum()) / a,
            "production_error_ratio": float((g["y"] - g["production"]).abs().sum()) / a,
        })
    table = pd.DataFrame(rows)
    out = rm.ROOT / P["backtest_table"]
    out.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(out, index=False, float_format="%.4f")
    return df, table


def summary(df, table):
    out = {}
    for group in ("seen", "held_out"):
        q = df[df["group"] == group]
        a = (q["y"] - q["A"]).abs()
        for name in ("final", "production"):
            e = (q["y"] - q[name]).abs()
            res = {"all_weeks": 1 - e.sum() / a.sum()}
            for split in ("validation", "test"):
                m = q["split"] == split
                res[split] = 1 - e[m].sum() / a[m].sum()
            for wt in ("normal", "promo"):
                m = q["week_type"] == wt
                res[f"{wt}_weeks"] = 1 - e[m].sum() / a[m].sum()
            t = table[table["group"] == group][f"{name}_error_ratio"]
            res["weeks_worse_than_A"] = int((t > 1).sum())
            res["worst_week_ratio"] = float(t.max())
            out[f"{group}_{name}"] = {k: round(float(v), 4) for k, v in res.items()}
    return out


def save(bt):
    import sklearn

    from demandlens.models.predict import save_model
    from demandlens.models.registry import get_model

    df, m = rm.DATA[L]
    cols = rm.BASE_COLS + rm.EV_SETS[EVENTS]
    fit = m.category_id.isin(rm.seen) & ~m.target_outage
    model = get_model(MODEL, {}, cols, TARGET, rm.SEED, shrink=W_NORMAL)
    model.fit(df.loc[fit, cols], m.loc[fit, "y"])
    last7 = df.loc[fit, "purchase_last7_total"]
    card = {
        "model": MODEL,
        "variant": "shrunk_to_last_week_by_week_type",
        "params": {},
        "target": TARGET,
        "shrink_weight": W_NORMAL,
        "promo_weeks": {
            "min_days": MIN_DAYS,
            "shrink_weight": W_PROMO,
            "rule": f"promo week if the forecast week or the last 7 input days contain at least {MIN_DAYS} promotion days",
        },
        "fallback": {
            "weeks": int(P["fallback_weeks"]),
            "threshold": float(P["fallback_threshold"]),
            "scope": "normal weeks only; promo weeks keep the promo weight",
        },
        "formula": f"forecast = last_week + w * ({MODEL} {TARGET} model - last_week), w = {W_NORMAL} in normal weeks, {W_PROMO} in promo weeks, 0 in normal weeks under fallback",
        "lookback_days": L,
        "horizon_days": rm.HORIZON,
        "dataset": rm.CFG["outputs"]["daily"],
        "category_scheme": "product_home (original pre-December 2019 category ids)",
        "training_categories": sorted(rm.seen, key=int),
        "held_out_categories": sorted(rm.held, key=int),
        "use_behavior": True,
        "use_category": False,
        "features": cols,
        "holidays": [],
        "events": {"promo_days": rm.EVENTS["promo_days"]},
        "requires_promo_calendar": True,
        "training_period": {
            "input_start": rm.CFG["eligibility"]["start"],
            "target_end": str(m.loc[fit, "target_end_date"].max()),
            "fit_scope": "all seen-category windows whose target does not touch a site-wide outage",
            "n_windows": int(fit.sum()),
        },
        "training_range": {"purchase_last7_total": [float(last7.min()), float(last7.max())]},
        "selection": {
            "rule": "chosen after the test weeks were scored, on all 11 validation and test origins; not the course report's final model",
            "backtest_promo_days": "detected from site-wide purchase and view jumps, standing in for a merchant calendar",
            "backtest": bt,
        },
        "seed": rm.SEED,
        "sklearn_version": sklearn.__version__,
    }
    save_model(model, card, rm.ROOT / P["model_path"], rm.ROOT / P["card_path"])
    print("production model saved:", card["formula"], flush=True)


def main():
    df, table = backtest()
    bt = summary(df, table)
    print(pd.DataFrame(bt).T.to_string(), flush=True)
    save(bt)


if __name__ == "__main__":
    main()
