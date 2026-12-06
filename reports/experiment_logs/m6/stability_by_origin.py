import json
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[3]
PRED = ROOT / "reports" / "predictions"
OUT = ROOT / "reports" / "tables" / "stability_by_origin.csv"
KEY = ["category_id", "target_start_date", "split"]


def reference(final_model):
    """The runner-up shrunk candidate: the best other family on the CV whose CV-chosen weight
    is above 0 (a family at w = 0 would only repeat baseline A)."""
    cfg = yaml.safe_load((ROOT / "config" / "product_home.yaml").read_text(encoding="utf-8"))
    metric = cfg["modelling"].get("selection_metric", "mae_seen")
    cv = pd.read_csv(ROOT / cfg["outputs"]["reports_dir"] / "shrink_cv.csv")
    best = cv.sort_values(metric, ascending=metric.startswith(("mae_", "wape_")), kind="mergesort").drop_duplicates("model")
    best = best[(best.model != final_model) & (best.w > 0)]
    if best.empty:
        raise SystemExit("no other family has a CV-chosen shrink weight above 0")
    r = best.iloc[0]
    name = f"{r.model}_{r.target}_L{int(r.lookback)}_{r.events}"
    return f"{name}.csv", float(r.w), f"{r.model}_{r.target}_L{int(r.lookback)}_w{r.w}"


def load(name):
    df = pd.read_csv(PRED / name, dtype={"category_id": str})
    return df[KEY + ["input_end_date", "y_true", "y_pred"]]


def main():
    final_file = sorted(PRED.glob("final_*.csv"))
    if len(final_file) != 1:
        raise SystemExit(f"expected one final_*.csv in {PRED}, found {len(final_file)}")
    final = load(final_file[0].name)
    base = load("baseline_A_L7.csv").rename(columns={"y_pred": "A"})[KEY + ["A"]]
    ref_file, ref_w, label = reference(final_file[0].stem.split("_")[1])
    ref = load(ref_file).rename(columns={"y_pred": "ref"})[KEY + ["ref"]]
    df = final.merge(base, on=KEY).merge(ref, on=KEY)
    df["ref_shrunk"] = (df["A"] + ref_w * (df["ref"] - df["A"])).clip(lower=0)
    split = json.loads((ROOT / "config" / "category_split_product_home.json").read_text(encoding="utf-8"))
    seen = set(split["seen"])
    df["group"] = ["seen" if c in seen else "held_out" for c in df["category_id"]]
    rows = []
    for (part, origin), g in df.groupby(["split", "input_end_date"], sort=True):
        for group, q in (("all", g), ("seen", g[g.group == "seen"]), ("held_out", g[g.group == "held_out"])):
            mae_a = (q.y_true - q.A).abs().mean()
            mae_f = (q.y_true - q.y_pred).abs().mean()
            mae_r = (q.y_true - q.ref_shrunk).abs().mean()
            rows.append({
                "split": part,
                "origin": origin,
                "group": group,
                "n": len(q),
                "mae_baseline_A": mae_a,
                "mae_final": mae_f,
                f"mae_{label}": mae_r,
                "improve_final": 1 - mae_f / mae_a,
                f"improve_{label}": 1 - mae_r / mae_a,
            })
    table = pd.DataFrame(rows)
    table.to_csv(OUT, index=False, float_format="%.4f")
    print(f"written: {OUT.relative_to(ROOT)}")
    view = table[table.group == "all"][["split", "origin", "improve_final", f"improve_{label}"]]
    print(view.round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
