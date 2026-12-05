"""Reproduce the audit numbers recorded in docs/evaluation_protocol.md.

Run with the project virtual environment from the repository root:

    .venv\\Scripts\\python.exe -u reports\\experiment_logs\\m6\\audit_checks.py

Three things are measured, all on the base arm of the evaluation protocol:

1. the validation error of the shipped arm, of the same arm with trailing-only
   promo labels, and of the same arm with no promo labels (outage imputation
   kept in all three);
2. the constant columns, exact identities, rank and condition number of the
   design matrix used to fit that arm;
3. the number of rows the arm is actually fitted on.

Expected output is stored next to this file in run_log.md. Nothing here writes
to the repository; the script only reads processed data and retrains in memory.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

import demandlens.features.events as ev  # noqa: E402
import demandlens.models.train as tr  # noqa: E402
from demandlens.evaluation.ablation import EXPERIMENT_BASE  # noqa: E402


def val_errors(res):
    v = res["predictions"]
    v = v[v["split"] == "validation"]
    e = (v["y"] - v["y_pred"]).abs()
    return float(e.mean()), float(e.median()), float(e.max()), len(v)


def report(tag, res, promo, outage):
    mae, med, mx, n = val_errors(res)
    print(
        f"{tag:<24} MAE {mae:9.4f} | median {med:7.3f} | max {mx:10.1f} "
        f"| cells {n} | promo {promo} outage {outage}"
    )
    return mae


shipped = ev.detect_site_events
captured = {}


def capture(*args, **kwargs):
    out = shipped(*args, **kwargs)
    captured["centred"] = out
    captured["rows"] = args[0] if args else kwargs.get("daily_rows")
    return out


tr.detect_site_events = capture
base = tr.train_and_predict(dict(EXPERIMENT_BASE))
mae_centred = report(
    "shipped (centred)", base,
    len(captured["centred"]["promo_days"]), len(captured["centred"]["outage_days"]),
)
print(f"fit rows {base['n_train']}", flush=True)

# Trailing-only definition: same thresholds, reference period is the past 15 days.
site = ev.site_totals(captured["rows"])
ref_p = site["purchase"].rolling(15, min_periods=5).median()
ref_v = site["views"].rolling(15, min_periods=5).median()
p_ratio = site["purchase"] / ref_p
v_ratio = site["views"] / ref_v
promo = ((v_ratio >= 1.2) | (p_ratio >= 1.3)) & ~((p_ratio < 0.2) & (v_ratio < 1.2))
trailing = sorted(site.index[promo])

patched = dict(captured["centred"])
patched["promo_days"] = trailing
tr.detect_site_events = lambda *a, **k: patched
res_trailing = tr.train_and_predict(dict(EXPERIMENT_BASE))
mae_trailing = report("trailing 15 days", res_trailing, len(trailing), len(patched["outage_days"]))

patched_none = dict(captured["centred"])
patched_none["promo_days"] = []
tr.detect_site_events = lambda *a, **k: patched_none
res_none = tr.train_and_predict(dict(EXPERIMENT_BASE))
mae_none = report("no promo labels", res_none, 0, len(patched_none["outage_days"]))

print(f"\ndelta trailing vs shipped: {mae_trailing - mae_centred:+.2f} "
      f"({mae_trailing / mae_centred - 1:+.1%})")
print(f"delta none vs shipped:     {mae_none - mae_centred:+.2f} "
      f"({mae_none / mae_centred - 1:+.1%})")

# Design matrix as fitted: train windows, before any dropping inside the model.
data = base["data"]
cols = data["feature_cols"]
idx = tr.fit_indices(data, "train")
rows = [data["rows"][i] for i in idx]
X = pd.DataFrame([{c: float(r[c]) for c in cols} for r in rows], columns=cols)
print(f"\nfit rows {len(rows)} | feature columns {len(cols)}")

constant = [c for c in cols if X[c].std() == 0]
print(f"constant columns: {len(constant)}")
for c in constant:
    print(f"  {c} = {X[c].iloc[0]:.3f}")

kept = X.loc[:, X.std() > 0]
Z = (kept - kept.mean()) / kept.std(ddof=0)
s = np.linalg.svd(Z.to_numpy(), compute_uv=False)
print(f"kept columns {kept.shape[1]}")
print(f"smallest singular values {np.round(s[-4:], 8).tolist()}")
print(f"rank {int((s > 1e-10).sum())} of {len(s)} | condition number {s[0] / s[-1]:.3e}")

p7 = X["purchase_last7_total"].to_numpy()
p14 = X["purchase_last14_total"].to_numpy()
pavg = X["purchase_last7_avg"].to_numpy()
prev7 = X["purchase_prev7_total"].to_numpy()
print(f"max |last14 - (last7 + prev7)| = {np.abs(p14 - (p7 + prev7)).max():.6f}")
print(f"max |avg - last7 / 7|          = {np.abs(pavg - p7 / 7.0).max():.6f}")
