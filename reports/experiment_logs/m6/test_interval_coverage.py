"""Measure how well the validation band covers the test cells.

The frozen run's `prediction_interval` table reports the band and its width on the
test split but leaves the coverage columns NaN: leave-one-origin-out does not apply
there, and `prediction_interval` does not compute plain coverage either. The number
that matters for 13.3 item 5 -- the share of test cells the validation band contains
-- therefore existed only in prose in `run_log.md`.

This script produces it as a file. It reads the prediction files, rebuilds the band
through the same function the frozen run used, and writes
`reports/tables/test/prediction_interval_test_coverage.csv`. Nothing is fitted,
nothing already written is modified, and no evaluation code is changed.

Usage:
    .venv\\Scripts\\python.exe reports\\experiment_logs\\m6\\test_interval_coverage.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from demandlens.evaluation.ablation import (  # noqa: E402
    FINAL,
    INTERVAL_LEVELS,
    load_predictions,
    prediction_interval,
)

OUT = ROOT / "reports" / "tables" / "test" / "prediction_interval_test_coverage.csv"


def main() -> None:
    preds = load_predictions(ROOT / "reports" / "predictions")
    config = sorted(preds.loc[preds["model"] == FINAL, "config_name"].unique())[0]
    own = preds[(preds["model"] == FINAL) & (preds["config_name"] == config)].reset_index()

    bands = prediction_interval(preds, "val", model=FINAL, levels=INTERVAL_LEVELS)
    test = own[own["split"] == "test"]
    resid = np.abs(test["y_true"].to_numpy(dtype=float) - test["y_pred"].to_numpy(dtype=float))
    origins = test["target_start_date"].to_numpy()
    uniq = pd.unique(origins)

    rows = []
    for _, b in bands.iterrows():
        level, band = float(b["level"]), float(b["band"])
        covered = resid <= band
        per_origin = [float(covered[origins == o].mean()) for o in uniq]
        rows.append({
            "level": level,
            "band": band,
            "coverage_test": float(covered.mean()),
            "coverage_min_origin": float(min(per_origin)),
            "coverage_max_origin": float(max(per_origin)),
            "mean_resid_test": float(resid.mean()),
            "n_test": int(len(resid)),
            "n_origins": int(len(uniq)),
            "band_source": "validation residuals of the final model",
        })

    OUT.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).round(4).to_csv(OUT, index=False)
    print(f"written: {OUT.relative_to(ROOT)}")
    for r in rows:
        print(f"  level {r['level']:.2f}  band {r['band']:8.2f}  "
              f"coverage_test {r['coverage_test']:.4f}  "
              f"per-origin {r['coverage_min_origin']:.3f}-{r['coverage_max_origin']:.3f}")


if __name__ == "__main__":
    main()
