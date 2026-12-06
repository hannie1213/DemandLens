import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
PRED = ROOT / "reports" / "predictions"
OUT = ROOT / "reports" / "tables" / "stability_by_origin.csv"
KEY = ["category_id", "target_start_date", "split"]
REFERENCE = ("rf_logratio_L28_input.csv", 0.1)


def load(name):
    df = pd.read_csv(PRED / name, dtype={"category_id": str})
    return df[KEY + ["input_end_date", "y_true", "y_pred"]]


def main():
    final_file = sorted(PRED.glob("final_*.csv"))
    if len(final_file) != 1:
        raise SystemExit(f"expected one final_*.csv in {PRED}, found {len(final_file)}")
    final = load(final_file[0].name)
    base = load("baseline_A_L7.csv").rename(columns={"y_pred": "A"})[KEY + ["A"]]
    ref = load(REFERENCE[0]).rename(columns={"y_pred": "ref"})[KEY + ["ref"]]
    df = final.merge(base, on=KEY).merge(ref, on=KEY)
    df["ref_shrunk"] = df["A"] + REFERENCE[1] * (df["ref"] - df["A"])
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
                "mae_rf_logratio_L28_w0.1": mae_r,
                "improve_final": 1 - mae_f / mae_a,
                "improve_rf_logratio_L28_w0.1": 1 - mae_r / mae_a,
            })
    table = pd.DataFrame(rows)
    table.to_csv(OUT, index=False, float_format="%.4f")
    print(f"written: {OUT.relative_to(ROOT)}")
    view = table[table.group == "all"][["split", "origin", "improve_final", "improve_rf_logratio_L28_w0.1"]]
    print(view.round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
