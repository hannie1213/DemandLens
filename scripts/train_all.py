from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "scripts" / "experiments" / "product_home"


def run(script: Path, *args: str) -> None:
    print(f"\n=== {script.relative_to(ROOT)} {' '.join(args)}", flush=True)
    subprocess.run([sys.executable, str(script), *args], cwd=ROOT, check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-comparison", action="store_true",
                    help="skip run_models.py and reuse reports/tables/product_home/cv_all_configs.csv")
    args = ap.parse_args()
    if not args.skip_comparison:
        run(EXP / "run_models.py")
    run(EXP / "run_shrink.py")
    run(EXP / "run_production.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
