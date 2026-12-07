#!/usr/bin/env python3
"""export_figures.py - M6: step 6 of 7.13, draw the report figures.

    weekly error      -> reports/figures/weekly_regime.png
    model comparison  -> reports/figures/e1_model_comparison.png
    category errors   -> reports/figures/e5_category_errors.png
    feature importance-> reports/figures/feature_importance.png

It also writes the decision-tree rules of 13.3 item 4 (tree_rules.csv/.txt).
Every number is read from a table on disk; nothing is rescored here. Three
exceptions, all explained: weekly_regime.csv is aggregated from the saved
prediction files (no model is fitted), feature_importance.csv is computed
through ablation.permutation_importance when absent (about two minutes), and
the tree rules need one fit through M5's engine (about twenty seconds).

    python scripts/export_figures.py
    python scripts/export_figures.py --tables-dir reports/tables --out-dir reports/figures
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from demandlens.evaluation.ablation import format_tree_rules, tree_rules  # noqa: E402

BLUE = "#4C72B0"
RED = "#C44E52"
ORANGE = "#DD8452"
GREEN = "#2E8B57"
GREY = "#7F7F7F"
LIGHT = "#B8B8B8"
DPI = 130
SERIF = {"font.family": "serif", "font.serif": ["Times New Roman", "Liberation Serif", "DejaVu Serif"],
         "font.size": 12, "axes.titlesize": 13, "legend.fontsize": 12, "mathtext.fontset": "stix"}

E1_FILE = "e1_model_comparison.csv"
E5_FILE = "e5_category_errors.csv"
IMPORTANCE_FILE = "feature_importance.csv"
WEEKLY_FILE = "weekly_regime.csv"
WEEKLY_SERIES = (  # (column, E1 label, legend, colour), in bar order; colours validated for colour blindness
    ("weekly_avg", "B_L28", "Baseline B (28-day average)", "#f47230"),
    ("unshrunk", "cat", "CatBoost (unshrunk)", "#00b894"),
    ("final", "final", "Final model (w = 0.2)", "#257de0"),
)


def _read(path):
    return pd.read_csv(path, encoding="utf-8-sig", dtype={"category_id": str})


def _base_label(label):
    """Short display name: B_L14 -> weekly avg L14, final carries its weight."""
    if label.startswith("B_L"):
        return f"weekly avg L{label[3:]}"
    if label == "final":
        card = json.loads((ROOT / "models" / "model_card.json").read_text(encoding="utf-8"))
        return f"final (shrink w={card['shrink_weight']})"
    return label


def weekly_regime_table(e1, tables_dir):
    """Each forecast's error per week divided by that of baseline A, from the saved prediction files."""
    configs = e1.drop_duplicates("label").set_index("label")["config_name"]
    key = ["category_id", "target_start_date", "split"]

    def load(label, column):
        df = pd.read_csv(ROOT / "reports" / "predictions" / f"{configs[label]}.csv", dtype={"category_id": str})
        return df[key + ["input_end_date", "y_true", "y_pred"]].rename(columns={"y_pred": column})

    df = load("baseline_A", "A")
    for column, label, _, _ in WEEKLY_SERIES:
        df = df.merge(load(label, column)[key + [column]], on=key, validate="one_to_one")
    split = json.loads((ROOT / "config" / "category_split_product_home.json").read_text(encoding="utf-8"))
    seen = df["category_id"].isin(set(split["seen"]))

    rows = []
    for group, part in (("all", df), ("seen", df[seen]), ("held_out", df[~seen])):
        for (split_name, origin, start), q in part.groupby(["split", "input_end_date", "target_start_date"]):
            err_a = (q["y_true"] - q["A"]).abs().sum()
            row = {"group": group, "split": split_name, "origin": origin, "target_start": start,
                   "n_categories": len(q), "error_A_total": err_a}
            for column, label, _, _ in WEEKLY_SERIES:
                row[f"{column}_error_ratio"] = (q["y_true"] - q[column]).abs().sum() / err_a
                row[f"{column}_config"] = configs[label]
            rows.append(row)
    table = pd.DataFrame(rows).sort_values(["group", "target_start"], kind="mergesort").reset_index(drop=True)
    table.to_csv(tables_dir / WEEKLY_FILE, index=False, float_format="%.4f")
    return table


def fig_weekly_regime(table, out):
    """Grouped bars: each forecast's weekly error relative to baseline A, seen categories, log scale."""
    t = table[table["group"] == "seen"].sort_values("target_start").reset_index(drop=True)
    x = np.arange(len(t)) + np.where(t["split"] == "test", 0.6, 0.0)
    width, gap = 0.24, 0.02

    with plt.rc_context(SERIF):
        _draw_weekly_regime(t, x, width, gap, out)


def _draw_weekly_regime(t, x, width, gap, out):
    fig, ax = plt.subplots(figsize=(10, 4.8))
    for i, (column, _, name, color) in enumerate(WEEKLY_SERIES):
        ax.bar(x + (i - 1) * (width + gap), np.log2(t[f"{column}_error_ratio"]), width,
               color=color, label=name, zorder=2)
    ax.axhline(0, color="#c2c2c2", linewidth=0.9, zorder=1)

    ticks = np.arange(-2, 3)
    ax.set_yticks(ticks)
    ax.set_yticklabels([f"{2.0 ** k:g}×" for k in ticks])
    ax.set_ylim(np.log2(t[[f"{c}_error_ratio" for c, *_ in WEEKLY_SERIES]].to_numpy().min()) - 0.3, 3.0)
    ax.yaxis.grid(True, color="#e7e7e7", linewidth=0.75, zorder=0)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{d.day} {d:%b}" for d in pd.to_datetime(t["target_start"])])
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)
    ax.tick_params(length=0)

    ax.set_title("Weekly MAE relative to baseline A, seen categories", loc="left")
    ax.set_xlabel("Forecast window start (December to January: validation; February: test)")
    ax.set_ylabel("MAE / MAE of baseline A (log scale)")
    ax.legend(loc="upper left", ncol=3, frameon=False)
    fig.savefig(out / "weekly_regime.png", dpi=220, bbox_inches="tight")
    plt.close(fig)


def fig_model_comparison(e1, out):
    """Horizontal MAE bars with baseline A as the reference line."""
    rows = e1[e1["group"] == "all"].sort_values("mae", ascending=True).reset_index(drop=True)
    base_mae = float(rows.loc[rows["label"] == "baseline_A", "mae"].iloc[0])
    n_samples = int(rows["n_samples"].iloc[0])

    colors = []
    for label in rows["label"]:
        if label == "baseline_A":
            colors.append(GREY)
        elif label.startswith("B_L"):
            colors.append(LIGHT)
        elif label == "final":
            colors.append(GREEN)
        else:
            colors.append(BLUE)

    fig, ax = plt.subplots(figsize=(9, 5.6))
    y = np.arange(len(rows))
    ax.barh(y, rows["mae"], color=colors, height=0.68)
    ax.set_yticks(y)
    ax.set_yticklabels([_base_label(v) for v in rows["label"]])
    ax.invert_yaxis()
    ax.axvline(base_mae, color=GREY, linestyle="--", linewidth=1.2,
               label=f"baseline A = {base_mae:.1f}")

    for yi, (_, row) in zip(y, rows.iterrows()):
        text = f"{row['mae']:.1f}"
        if not np.isnan(row["improve_vs_A"]):
            text += f"   {row['improve_vs_A']:+.1%}"
        ax.annotate(text, (row["mae"], yi), va="center", ha="left", fontsize=8,
                    xytext=(4, 0), textcoords="offset points")

    ax.set_xlim(0, float(rows["mae"].max()) * 1.30)
    ax.set_xlabel("MAE (purchase events per category-week)")
    ax.set_title("Model comparison on validation (all categories)")
    ax.legend(loc="upper right", fontsize=8, frameon=False)
    ax.text(0.0, -0.16, f"{n_samples:,} category-weeks; annotation = MAE and gain over baseline A; "
                        "weekly avg lines are the two B baselines",
            transform=ax.transAxes, fontsize=7.5, color=GREY)
    fig.savefig(out / "e1_model_comparison.png", dpi=DPI, bbox_inches="tight")
    plt.close(fig)


def fig_category_errors(e5, out):
    """Left: how concentrated the error is. Right: which categories are hard."""
    share = e5.sort_values("error_share", ascending=False).reset_index(drop=True)
    top = share.head(15).copy()

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))

    x = np.arange(len(top))
    ax1.bar(x, top["error_share"] * 100, color=BLUE, width=0.7)
    ax1.set_xticks(x)
    ax1.set_xticklabels([f"#{i + 1}" for i in x], fontsize=8)
    ax1.set_xlabel("category rank by share of total absolute error")
    ax1.set_ylabel("share of total error (%)")
    ax1.set_title("Error concentration (E5, final model vs baseline A)")

    cum = share["error_share"].cumsum() * 100
    twin = ax1.twinx()
    twin.plot(x, cum.head(len(top)), color=RED, marker="o", markersize=4, linewidth=1.6)
    twin.axhline(50, color=RED, linestyle=":", linewidth=1)
    twin.set_ylim(0, 102)
    twin.set_ylabel("cumulative share (%)")
    top6 = cum.iloc[5]
    ax1.text(0.38, 0.80, f"top 6 of {len(share)} categories\n= {top6:.1f}% of all absolute error",
             transform=ax1.transAxes, fontsize=8.5, color=RED)

    hard = e5[e5["mean_true"] > 0]
    for name, color, label in (("seen", BLUE, "seen in training"),
                               ("held_out", ORANGE, "held out")):
        part = hard[hard["group"] == name] if "group" in hard else pd.DataFrame()
        if len(part):
            ax2.scatter(part["mean_true"], part["mae"], s=14, alpha=0.6, color=color,
                        label=f"{label} (n={len(part)})", linewidths=0)
    lims = [1, float(hard["mean_true"].max()) * 1.6]
    ax2.plot(lims, lims, linestyle="--", color=GREY, linewidth=1,
             label="MAE = true level (100% error)")
    ax2.set_xscale("log")
    ax2.set_yscale("log")
    ax2.set_xlabel("mean true purchases per week (log)")
    ax2.set_ylabel("MAE (log)")
    ax2.set_title("Where the error sits: category size vs error")
    ax2.legend(fontsize=8, frameon=False, loc="upper left")

    if "group" not in e5:
        ax2.text(0.02, 0.02, "group column missing (e5_category_errors.csv was built without "
                             "category groups)", transform=ax2.transAxes,
                 fontsize=7.5, color=GREY)
    fig.tight_layout()
    fig.savefig(out / "e5_category_errors.png", dpi=DPI, bbox_inches="tight")
    plt.close(fig)


def fig_feature_importance(importance, out):
    """One panel per model, top features by relative MAE increase, log scale."""
    titles = {"knn": "KNN", "tree": "Decision tree", "rf": "Random forest"}
    models = [m for m in ("knn", "tree", "rf") if m in set(importance["model"])]
    fig, axes = plt.subplots(1, len(models), figsize=(13, 4.8), sharex=True)
    axes = np.atleast_1d(axes)

    top_n = 8
    for ax, name in zip(axes, models):
        part = importance[importance["model"] == name]
        base = float(part["base_mae"].iloc[0])
        shown = (part[part["delta_share"] >= 1e-3]
                 .sort_values("delta_share", ascending=False).head(top_n)
                 .sort_values("delta_share"))
        y = np.arange(len(shown))
        ax.barh(y, shown["delta_share"], color=BLUE, height=0.62)
        ax.set_yticks(y)
        ax.set_yticklabels(shown["feature"], fontsize=8)
        ax.set_xscale("log")
        ax.set_xlim(1e-3, 60)
        for yi, (_, row) in zip(y, shown.iterrows()):
            ax.annotate(f"+{row['delta_share']:.3g}x", (row["delta_share"], yi), va="center",
                        ha="left", fontsize=7.5, xytext=(3, 0), textcoords="offset points")
        ax.set_title(f"{titles.get(name, name)} (base MAE {base:.1f})", fontsize=10)
        ax.set_xlabel("relative MAE increase (shuffled - base) / base")

    fig.suptitle("Permutation importance on validation (800 category-weeks, seed 42)", fontsize=11)
    fig.text(0.5, -0.04, "Each bar shuffles one feature and re-scores the fitted model. Bars show the "
                         "relative increase over the base MAE: +6.06x means the shuffled MAE is 7.06x "
                         "the base. Features below 1e-3 are omitted.",
             ha="center", fontsize=7.5, color=GREY)
    fig.tight_layout()
    fig.savefig(out / "feature_importance.png", dpi=DPI, bbox_inches="tight")
    plt.close(fig)


def _importance(tables_dir, sample):
    """Read the importance table, or build it once if it is not there yet."""
    path = tables_dir / IMPORTANCE_FILE
    if path.exists():
        return _read(path)
    from demandlens.evaluation.ablation import permutation_importance

    print(f"{IMPORTANCE_FILE} not found, computing permutation importance ...", flush=True)
    table = permutation_importance("val", sample=sample)
    table.to_csv(path, index=False, float_format="%.4f")
    return table


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tables-dir", default=str(ROOT / "reports" / "tables"))
    ap.add_argument("--out-dir", default=str(ROOT / "reports" / "figures"))
    ap.add_argument("--importance-sample", type=int, default=800,
                    help="validation rows for permutation importance when it has to be computed")
    args = ap.parse_args()

    tables_dir, out_dir = Path(args.tables_dir), Path(args.out_dir)
    missing = [n for n in (E1_FILE, E5_FILE) if not (tables_dir / n).exists()]
    if missing:
        raise SystemExit(f"missing table(s) {missing} in {tables_dir}; run scripts/run_experiments.py first")
    out_dir.mkdir(parents=True, exist_ok=True)

    e1 = _read(tables_dir / E1_FILE)
    fig_weekly_regime(weekly_regime_table(e1, tables_dir), out_dir)
    print(f"weekly_regime.png -> {out_dir}", flush=True)
    fig_model_comparison(e1, out_dir)
    print(f"e1_model_comparison.png -> {out_dir}", flush=True)
    fig_category_errors(_read(tables_dir / E5_FILE), out_dir)
    print(f"e5_category_errors.png -> {out_dir}", flush=True)
    fig_feature_importance(_importance(tables_dir, args.importance_sample), out_dir)
    print(f"feature_importance.png -> {out_dir}", flush=True)

    rules, meta = tree_rules()
    rules.to_csv(tables_dir / "tree_rules.csv", index=False, float_format="%.4f")
    (tables_dir / "tree_rules.txt").write_text(format_tree_rules(rules, meta), encoding="utf-8")
    print(f"tree_rules.csv/.txt -> {tables_dir} ({meta['n_leaves']} leaves, depth {meta['max_depth']})",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
