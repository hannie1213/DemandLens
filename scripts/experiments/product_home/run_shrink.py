from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_models as rm

WEIGHTS = [round(w, 1) for w in np.arange(0.0, 1.01, 0.1)]


def shrink(df, w):
    out = df.copy()
    out["y_pred"] = np.clip(out["A"] + w * (out["y_pred"] - out["A"]), 0, None)
    return out


def save_final():
    import sklearn

    from demandlens.models.predict import save_model
    from demandlens.models.registry import get_model

    cv = pd.read_csv(rm.OUT / "shrink_cv.csv")
    chosen = cv.sort_values("mae_seen").iloc[0]
    test = pd.read_csv(rm.OUT / "shrink_test.csv")
    test_row = test[(test.model == chosen.model) & (test.w == chosen.w)].iloc[0]
    L, mo, tgt, evs, w = int(chosen.lookback), chosen.model, chosen.target, chosen.events, float(chosen.w)
    params = json.loads(chosen.params)
    df, m = rm.DATA[L]
    cols = rm.BASE_COLS + rm.EV_SETS[evs]
    fit = m.category_id.isin(rm.seen) & ~m.target_outage
    model = get_model(mo, params, cols, tgt, rm.SEED, shrink=w)
    model.fit(df.loc[fit, cols], m.loc[fit, "y"])
    last7 = df.loc[fit, "purchase_last7_total"]

    def clean(row):
        return {k: (round(float(v), 4) if isinstance(v, (float, np.floating)) else (v.item() if hasattr(v, "item") else v)) for k, v in row.items()}

    card = {
        "model": mo,
        "variant": "shrunk_to_last_week",
        "params": params,
        "target": tgt,
        "shrink_weight": w,
        "formula": f"forecast = last_week + {w} * ({mo} {tgt} model - last_week)",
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
        "events": {"promo_days": rm.EVENTS["promo_days"]} if evs != "none" else {},
        "training_period": {
            "input_start": rm.CFG["eligibility"]["start"],
            "target_end": str(m.loc[fit, "target_end_date"].max()),
            "fit_scope": "all seen-category windows whose target does not touch a site-wide outage",
            "n_windows": int(fit.sum()),
        },
        "training_range": {"purchase_last7_total": [float(last7.min()), float(last7.max())]},
        "selection": {
            "rule": "lowest rolling-origin CV MAE on seen categories over (model, shrink weight)",
            "cv": clean(chosen.to_dict()),
            "test": clean(test_row.to_dict()),
        },
        "seed": rm.SEED,
        "sklearn_version": sklearn.__version__,
    }
    save_model(model, card, rm.ROOT / rm.MCFG["model_path"])
    print("final model saved:", card["formula"], f"L={L}", evs, flush=True)


def main():
    if "--final-only" in sys.argv:
        save_final()
        return
    best = pd.read_csv(rm.OUT / "cv_all_configs.csv")
    best = best[best.events != "all"].sort_values("mae_seen").drop_duplicates("model")
    configs = [(int(r.lookback), r.model, r.target, r.events, json.loads(r.params)) for _, r in best.iterrows()]

    cv_runs = Parallel(n_jobs=len(configs), backend="threading")(delayed(rm.run_cv)(*c) for c in configs)
    rows = []
    for c, r in zip(configs, cv_runs):
        for w in WEIGHTS:
            rows.append({**dict(zip(rm.KEY, (c[0], c[1], c[2], c[3], json.dumps(c[4], sort_keys=True)))), "w": w, **rm.score(shrink(r, w))})
    cv = pd.DataFrame(rows)
    cv.to_csv(rm.OUT / "shrink_cv.csv", index=False, float_format="%.4f")

    chosen = cv.sort_values("mae_seen").iloc[0]
    best_w = cv.sort_values("mae_seen").drop_duplicates("model")
    print("best weight per model (CV, seen):")
    print(best_w[["model", "target", "lookback", "w", "imp_A_seen", "imp_A_held", "share_beat_A_seen"]].round(3).to_string(index=False))
    print("chosen on CV:", chosen.model, chosen.target, int(chosen.lookback), "w =", chosen.w, flush=True)

    by_model = {c[1]: c for c in configs}
    test_runs = Parallel(n_jobs=len(configs), backend="threading")(delayed(rm.run_test)(*by_model[m]) for m in best_w.model)
    out = []
    for (_, r), t in zip(best_w.iterrows(), test_runs):
        for w, kind in ((1.0, "model"), (r.w, "shrunk")):
            out.append({**{k: r[k] for k in rm.KEY}, "kind": kind, "w": w, **rm.score(shrink(t, w))})
    test = pd.DataFrame(out).drop_duplicates(["model", "w"])
    test["chosen_on_cv"] = (test.model == chosen.model) & (test.w == chosen.w)
    test.to_csv(rm.OUT / "shrink_test.csv", index=False, float_format="%.4f")
    print(test[["model", "kind", "w", "imp_A_seen", "imp_A_held", "share_beat_A_seen", "share_beat_A_held", "chosen_on_cv"]].round(3).to_string(index=False), flush=True)

    cv_by_model = {c[1]: r for c, r in zip(configs, cv_runs)}
    test_by_model = dict(zip(best_w.model, test_runs))
    write_predictions(cv_by_model, test_by_model, chosen)
    save_final()


PRED_COLUMNS = ["sample_id", "category_id", "input_end_date", "target_start_date", "target_end_date",
                "split", "model", "config_name", "y_true", "y_pred"]


def _unified(df, split, model, config_name):
    out = pd.DataFrame({
        "sample_id": df.category_id + "_" + df.input_end_date + "_L" + df.lookback.astype(int).astype(str),
        "category_id": df.category_id,
        "input_end_date": df.input_end_date,
        "target_start_date": (pd.to_datetime(df.target_end_date) - pd.Timedelta(days=rm.HORIZON - 1)).dt.strftime("%Y-%m-%d"),
        "target_end_date": df.target_end_date,
        "split": split,
        "model": model,
        "config_name": config_name,
        "y_true": df.y,
        "y_pred": df.y_pred.round(2),
    })
    return out[PRED_COLUMNS]


def write_predictions(cv_by_model, test_by_model, chosen):
    out_dir = rm.ROOT / "reports" / "predictions"
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    for model, r in cv_by_model.items():
        name = f"{model}_{r.target.iloc[0]}_L{int(r.lookback.iloc[0])}_{r.events.iloc[0]}"
        files[name] = (model, [("validation", r), ("test", test_by_model[model])])
    for split, origins, outage_filter in (("validation", rm.CV_ORIGINS, True), ("test", rm.TEST_ORIGINS, False)):
        for b in rm.baseline_rows(origins, outage_filter):
            nm, L = b.model.iloc[0], int(b.lookback.iloc[0])
            if nm == "baseline_A" and L != 7 or nm == "baseline_B" and L == 7:
                continue
            files.setdefault(f"{nm}_L{L}", (nm, []))[1].append((split, b))
    final = f"final_{chosen.model}_{chosen.target}_L{int(chosen.lookback)}_{chosen.events}_w{chosen.w}"
    files[final] = ("final", [("validation", shrink(cv_by_model[chosen.model], chosen.w)),
                              ("test", shrink(test_by_model[chosen.model], chosen.w))])
    for name, (model, parts) in files.items():
        df = pd.concat([_unified(d, split, model, name) for split, d in parts], ignore_index=True)
        df.to_csv(out_dir / f"{name}.csv", index=False)
    print(f"wrote {len(files)} prediction files to {out_dir}", flush=True)


if __name__ == "__main__":
    main()
