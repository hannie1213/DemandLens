from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
import yaml
from joblib import Parallel, delayed

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from demandlens.data.quality import read_daily
from demandlens.features.build_features import build_features, feature_columns
from demandlens.features.events import EVENT_FEATURES, EVENT_SETS, add_event_features, detect_site_events, impute_outage_purchases
from demandlens.features.windows import make_windows
from demandlens.models.baselines import all_baselines
from demandlens.models.predict import save_model
from demandlens.models.registry import DEFAULT_PARAMS, MODEL_NAMES, TARGET_TYPES, TUNING_GRIDS, get_model
from demandlens.models.train import frame, grid

CFG = yaml.safe_load((ROOT / "config" / "product_home.yaml").read_text(encoding="utf-8"))
PROFILE = sys.argv[sys.argv.index("--profile") + 1] if "--profile" in sys.argv else "product_home"
if PROFILE not in ("product_home", "two_month"):
    raise SystemExit(f"unknown profile {PROFILE!r}")
MCFG = {**CFG["modelling"], **(CFG["robustness_two_month"] if PROFILE == "two_month" else {})}
SEED = int(CFG["split"]["seed"])
OUT = ROOT / CFG["outputs"]["reports_dir"] / ("two_month_check" if PROFILE == "two_month" else "")
PRED = ROOT / "reports" / "predictions" / "product_home" / ("two_month_check" if PROFILE == "two_month" else "")
DAILY_PATH = ROOT / MCFG.get("daily", CFG["outputs"]["daily"])
SPLIT_PATH = ROOT / MCFG.get("split", CFG["outputs"]["split"])
LOOKBACKS = [int(x) for x in MCFG["lookbacks"]]
HORIZON = int(MCFG["horizon_days"])
TEST_ORIGINS = list(MCFG["test_origins"])
CV_ORIGINS = [d.strftime("%Y-%m-%d") for d in pd.date_range(MCFG["cv_origins_start"], MCFG["cv_origins_end"], freq="7D")]
N_JOBS = int(MCFG["n_jobs"])
EV_SETS = EVENT_SETS
KEY = ["lookback", "model", "target", "events", "params"]

if PROFILE == "two_month" and not SPLIT_PATH.exists():
    from demandlens.data.product_home import eligible_categories, make_category_split

    _d = pd.read_csv(DAILY_PATH, dtype={"category_id": str})
    _e = MCFG["eligibility"]
    _el = eligible_categories(_d, _e["start"], _e["end"], _e["dev_start"], _e["dev_end"], int(_e["min_dev_purchases"]), True)
    _v = yaml.safe_load((ROOT / "config" / "config.yaml").read_text(encoding="utf-8"))["m3"]["sources"]["multi_store"]["variants"]
    _s = make_category_split(_el, _v["10"]["selected_ids"], _v["20"]["selected_ids"], SEED, float(CFG["split"]["held_out_fraction"]))
    SPLIT_PATH.write_text(json.dumps({"days": _d.date.nunique(), **_s}, indent=1), encoding="utf-8")

split = json.loads(SPLIT_PATH.read_text(encoding="utf-8"))
held, seen = set(split["held_out"]), set(split["seen"])
eligible = set(split["eligible"])
raw = [r for r in read_daily(DAILY_PATH) if r["category_id"] in eligible]
ev = detect_site_events(raw)
EVENTS = {"promo_days": ev["promo_days"], "season_days": [], "outage_days": ev["outage_days"]}


daily = impute_outage_purchases(raw, EVENTS["outage_days"])
FCFG = {"daily_rows": daily, "category_ids": [], "holidays": []}
BASE_COLS = feature_columns(FCFG, True, False)


def prepare(L):
    windows, _ = make_windows(daily, L, HORIZON, 1)
    rows = build_features(windows, FCFG, True, False)
    rows = add_event_features(rows, EVENTS)
    meta = pd.DataFrame([{k: r[k] for k in ("category_id", "input_end_date", "target_end_date")} for r in rows])
    meta["y"] = [float(r["y"]) for r in rows]
    meta["lookback"] = L
    t0 = pd.to_datetime(meta.target_end_date) - pd.Timedelta(days=HORIZON - 1)
    t1 = pd.to_datetime(meta.target_end_date)
    od = pd.to_datetime(sorted(EVENTS["outage_days"]))
    meta["target_outage"] = [bool(((od >= a) & (od <= b)).any()) for a, b in zip(t0, t1)]
    evmask = meta.input_end_date.isin(CV_ORIGINS + TEST_ORIGINS).to_numpy()
    b = all_baselines([rows[i] for i in np.where(evmask)[0]], daily)
    meta["A"] = np.nan
    meta["B"] = np.nan
    meta.loc[evmask, "A"] = b["last_week"]
    meta.loc[evmask, "B"] = b["weekly_average"]
    return frame(rows, BASE_COLS + EVENT_FEATURES), meta


DATA = {L: prepare(L) for L in LOOKBACKS}
_common = set.intersection(*[set(zip(m.category_id, m.input_end_date)) for _, m in DATA.values()])
for _, m in DATA.values():
    m["common"] = [(c, o) in _common for c, o in zip(m.category_id, m.input_end_date)]


def run_cv(L, model, target, events, params):
    df, m = DATA[L]
    cols = BASE_COLS + EV_SETS[events]
    out = []
    for o in CV_ORIGINS:
        tr = (m.target_end_date < o) & m.category_id.isin(seen) & ~m.target_outage
        te = (m.input_end_date == o) & m.common & ~m.target_outage
        if tr.sum() == 0 or te.sum() == 0:
            continue
        est = get_model(model, params, cols, target, SEED)
        est.fit(df.loc[tr, cols], m.loc[tr, "y"])
        x = m[te].copy()
        x["y_pred"] = np.clip(est.predict(df.loc[te, cols]), 0, None)
        x["n_train"] = int(tr.sum())
        out.append(x)
    r = pd.concat(out) if out else pd.DataFrame()
    return _label(r, L, model, target, events, params)


def run_test(L, model, target, events, params):
    df, m = DATA[L]
    cols = BASE_COLS + EV_SETS[events]
    tr = (m.target_end_date < TEST_ORIGINS[0]) & m.category_id.isin(seen) & ~m.target_outage
    te = m.input_end_date.isin(TEST_ORIGINS) & m.common
    est = get_model(model, params, cols, target, SEED)
    est.fit(df.loc[tr, cols], m.loc[tr, "y"])
    x = m[te].copy()
    x["y_pred"] = np.clip(est.predict(df.loc[te, cols]), 0, None)
    x["n_train"] = int(tr.sum())
    return _label(x, L, model, target, events, params)


def _label(r, L, model, target, events, params):
    if len(r):
        r["model"], r["target"], r["events"] = model, target, events
        r["params"] = json.dumps(params, sort_keys=True)
        r["lookback"] = L
    return r


def safe_cv(*a):
    try:
        return run_cv(*a)
    except Exception as e:
        print("FAIL", a[:4], repr(e)[:200], flush=True)
        return pd.DataFrame()


def baseline_rows(origins, outage_filter):
    out = []
    for L, (_, m) in DATA.items():
        q = m[m.input_end_date.isin(origins) & m.common]
        if outage_filter:
            q = q[~q.target_outage]
        for nm in ("A", "B"):
            x = q.copy()
            x["y_pred"] = x[nm]
            x["n_train"] = 0
            out.append(_label(x, L, "baseline_" + nm, "-", "none", {}))
    return out


def score(r):
    out = {}
    for nm, q in (("seen", r[r.category_id.isin(seen)]), ("held", r[r.category_id.isin(held)])):
        mae = (q.y - q.y_pred).abs().mean()
        ma = (q.y - q.A).abs().mean()
        per = q.assign(e=(q.y - q.y_pred).abs(), a=(q.y - q.A).abs()).groupby("category_id")[["e", "a"]].mean()
        out[f"n_{nm}"] = len(q)
        out[f"mae_{nm}"] = mae
        out[f"imp_A_{nm}"] = 1 - mae / ma
        out[f"wape_{nm}"] = (q.y - q.y_pred).abs().sum() / q.y.sum()
        out[f"med_cat_imp_A_{nm}"] = (1 - per.e / per.a.replace(0, np.nan)).median()
        out[f"share_beat_A_{nm}"] = (per.e < per.a).mean()
    return out


def summarize(df):
    return pd.DataFrame([{**dict(zip(KEY, k)), **score(g)} for k, g in df.groupby(KEY)])


def two_month_test(S, t0):
    best = S[~S.model.str.startswith("baseline")].sort_values("mae_seen").drop_duplicates("model")
    jobs = [(int(r.lookback), r.model, r.target, r.events, json.loads(r.params)) for _, r in best.iterrows()]
    card_path = ROOT / CFG["modelling"]["model_path"]
    card_path = card_path.with_name("model_card.json")
    selected = None
    if card_path.exists():
        card = json.loads(card_path.read_text(encoding="utf-8"))
        if card.get("category_scheme", "").startswith("product_home"):
            evs = card["selection"]["cv"]["events"]
            selected = (min(int(card["lookback_days"]), max(LOOKBACKS)), card["model"], card["target"], evs, card["params"])
            jobs.append(selected)
    rs = Parallel(n_jobs=N_JOBS)(delayed(run_test)(*j) for j in jobs)
    tst = pd.concat(baseline_rows(TEST_ORIGINS, False) + rs, ignore_index=True)
    tst.to_csv(PRED / "test_predictions.csv.gz", index=False)
    TS = summarize(tst).drop_duplicates(KEY)
    if selected is not None:
        TS["selected_on_product_home"] = [
            (r.lookback, r.model, r.target, r.events, r.params) == (selected[0], selected[1], selected[2], selected[3], json.dumps(selected[4], sort_keys=True))
            for r in TS.itertuples()
        ]
    TS.to_csv(OUT / "test_summary.csv", index=False, float_format="%.4f")
    print(TS.sort_values("mae_seen").round(3).to_string(index=False), flush=True)
    print("done", round(time.time() - t0), "s", flush=True)


def main():
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    PRED.mkdir(parents=True, exist_ok=True)

    counts = []
    for L, (_, m) in DATA.items():
        counts.append({
            "lookback": L, "windows": len(m),
            "cv_eval_windows": int((m.input_end_date.isin(CV_ORIGINS) & m.common & ~m.target_outage).sum()),
            "test_eval_windows": int((m.input_end_date.isin(TEST_ORIGINS) & m.common).sum()),
            "seen_categories": len(seen), "held_out_categories": len(held),
        })
    pd.DataFrame(counts).to_csv(OUT / "split_counts.csv", index=False)
    ev["table"].reset_index().to_csv(OUT / "site_events.csv", index=False, float_format="%.4f")
    print(pd.DataFrame(counts).to_string(index=False))
    print("promo days:", EVENTS["promo_days"], "\noutage days:", EVENTS["outage_days"], flush=True)

    configs = [(L, mo, t, "input", DEFAULT_PARAMS[mo]) for L in LOOKBACKS for mo in MODEL_NAMES for t in TARGET_TYPES]
    configs.sort(key=lambda c: c[1] in ("svr", "rf"), reverse=True)
    res = Parallel(n_jobs=N_JOBS, verbose=5)(delayed(safe_cv)(*c) for c in configs)
    cv = pd.concat([r for r in res if len(r)] + baseline_rows(CV_ORIGINS, True), ignore_index=True)
    cv.to_csv(PRED / "cv_predictions_default.csv.gz", index=False)
    S = summarize(cv)
    S.to_csv(OUT / "cv_summary.csv", index=False, float_format="%.4f")
    print("stage 1 done", round(time.time() - t0), "s", flush=True)
    print(S.sort_values("mae_seen").head(20).round(3).to_string(index=False), flush=True)

    if PROFILE == "two_month":
        two_month_test(S, t0)
        return

    order = S[~S.model.str.startswith("baseline")].sort_values("mae_seen").drop_duplicates("model")
    tune_models = ["xgb", "lgbm", "cat"]
    tune_models += [mo for mo in order.model if mo not in tune_models and TUNING_GRIDS[mo]][:3]
    T = []
    for mo in tune_models:
        best = order[order.model == mo].iloc[0]
        for e in ("none", "input", "all"):
            if e == "input":
                jobs = [(int(best.lookback), mo, best.target, e, p) for p in grid(TUNING_GRIDS[mo])]
            else:
                jobs = [(int(best.lookback), mo, best.target, e, DEFAULT_PARAMS[mo])]
            rs = Parallel(n_jobs=N_JOBS)(delayed(safe_cv)(*j) for j in jobs)
            for j, r in zip(jobs, rs):
                if len(r):
                    T.append({**dict(zip(KEY, (j[0], j[1], j[2], j[3], json.dumps(j[4], sort_keys=True)))), **score(r)})
        print("tuned", mo, round(time.time() - t0), "s", flush=True)
    T = pd.DataFrame(T)
    T.to_csv(ROOT / "reports" / "tables" / "e6_tuning_results.csv", index=False, float_format="%.4f")
    allc = pd.concat([S[~S.model.str.startswith("baseline")], T], ignore_index=True).drop_duplicates(KEY)
    allc.to_csv(OUT / "cv_all_configs.csv", index=False, float_format="%.4f")
    best_per_model = allc.sort_values("mae_seen").drop_duplicates("model")
    chosen = best_per_model.iloc[0]

    rs = Parallel(n_jobs=N_JOBS)(
        delayed(run_test)(int(r.lookback), r.model, r.target, r.events, json.loads(r.params))
        for _, r in best_per_model.iterrows()
    )
    tst = pd.concat(baseline_rows(TEST_ORIGINS, False) + rs, ignore_index=True)
    tst.to_csv(PRED / "test_predictions.csv.gz", index=False)
    TS = summarize(tst)
    TS.to_csv(OUT / "test_summary.csv", index=False, float_format="%.4f")
    print(TS.sort_values("mae_seen").round(3).to_string(index=False), flush=True)

    L, mo, tgt, evs = int(chosen.lookback), chosen.model, chosen.target, chosen.events
    params = json.loads(chosen.params)
    df, m = DATA[L]
    cols = BASE_COLS + EV_SETS[evs]
    fit = m.category_id.isin(seen) & ~m.target_outage
    model = get_model(mo, params, cols, tgt, SEED)
    model.fit(df.loc[fit, cols], m.loc[fit, "y"])
    last7 = df.loc[fit, "purchase_last7_total"]
    test_row = TS[(TS.model == mo)].iloc[0].to_dict()
    card = {
        "model": mo,
        "variant": "tuned" if chosen.params != json.dumps(DEFAULT_PARAMS[mo], sort_keys=True) else "default",
        "params": params,
        "target": tgt,
        "lookback_days": L,
        "horizon_days": HORIZON,
        "dataset": CFG["outputs"]["daily"],
        "category_scheme": "product_home (original pre-December 2019 category ids)",
        "training_categories": sorted(seen, key=int),
        "held_out_categories": sorted(held, key=int),
        "use_behavior": True,
        "use_category": False,
        "features": cols,
        "holidays": [],
        "events": {"promo_days": EVENTS["promo_days"]} if evs != "none" else {},
        "training_period": {
            "input_start": str(pd.to_datetime(m.loc[fit, "input_end_date"]).min() - pd.Timedelta(days=L - 1))[:10],
            "target_end": str(m.loc[fit, "target_end_date"].max()),
            "fit_scope": "all seen-category windows whose target does not touch a site-wide outage",
            "n_windows": int(fit.sum()),
        },
        "training_range": {"purchase_last7_total": [float(last7.min()), float(last7.max())]},
        "selection": {
            "rule": "lowest rolling-origin CV MAE on seen categories",
            "cv": {k: (round(float(v), 4) if isinstance(v, (float, np.floating)) else v) for k, v in chosen.to_dict().items()},
            "test": {k: (round(float(v), 4) if isinstance(v, (float, np.floating)) else v) for k, v in test_row.items()},
        },
        "seed": SEED,
        "sklearn_version": sklearn.__version__,
    }
    save_model(model, card, ROOT / MCFG["model_path"])
    print("final model:", mo, tgt, f"L={L}", evs, params, flush=True)
    print("done", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
