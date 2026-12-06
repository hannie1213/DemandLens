"""Add the E1 entry list to models/metrics.json without rescoring anything.

The frozen test run wrote `model_comparison.all`, which holds only baseline A and the
final model. Every other entry of the E1 table is needed to read that comparison
honestly: on the test grid several entries score below the final model. Re-running the
pipeline to regenerate the file would rescore the test split, so this script instead
copies the numbers from the table the frozen run already wrote. Nothing is fitted,
nothing is predicted, and the existing keys are left untouched.

Usage:
    .venv\\Scripts\\python.exe reports\\experiment_logs\\m6\\append_e1_entries.py
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
METRICS = ROOT / "models" / "metrics.json"
E1 = ROOT / "reports" / "tables" / "test" / "e1_model_comparison.csv"


def _num(value: str) -> float | None:
    value = (value or "").strip()
    return float(value) if value else None


def main() -> None:
    before = json.loads(METRICS.read_text(encoding="utf-8"))
    with E1.open(encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r["group"] == "all"]

    entries = [
        {
            "label": r["label"],
            "config_name": r["config_name"],
            "n_samples": int(r["n_samples"]),
            "mae": _num(r["mae"]),
            "rmse": _num(r["rmse"]),
            "wape": _num(r["wape"]),
            "improve_vs_A": _num(r["improve_vs_A"]),
            "avg_rel_improve_vs_A": _num(r["avg_rel_improve_vs_A"]),
            "share_cats_beating_A": _num(r["share_cats_beating_A"]),
        }
        for r in rows
    ]
    entries.sort(key=lambda e: e["mae"])
    final_mae = next(e["mae"] for e in entries if e["label"] == "final")
    below = [e["label"] for e in entries if e["mae"] < final_mae]

    payload = dict(before)
    # kept at the top level on purpose: anything that iterates the three groups of
    # model_comparison (all / seen / held_out) keeps working unchanged
    payload["e1_all_entries"] = entries
    payload["provenance"] = {
        "frozen_run": before["generated_at"],
        "e1_all_entries_source": "reports/tables/test/e1_model_comparison.csv, group=all",
        "e1_all_entries_added": before["generated_at"][:10],
        "rescored_on_addition": False,
        "why": (
            "the frozen run wrote baseline_A and final only; the remaining entries are "
            "copied from the table it wrote, so the test split was not scored again"
        ),
        "rank_note": (
            f"entries are ordered by test MAE; {len(below)} entries score below the final "
            f"model ({', '.join(below)})"
        ),
    }

    # every pre-existing key must survive byte for byte
    for key, value in before.items():
        assert payload[key] == value, key

    METRICS.write_text(
        json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"entries added: {len(entries)}")
    for e in entries:
        print(f"  {e['label']:<16} MAE {e['mae']:>10.4f}")


if __name__ == "__main__":
    main()
