from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from demandlens.data.product_home import (
    aggregate_product_month,
    assign_home,
    attribute_to_home,
    category_name_table,
    coverage_by_month,
    dropped_by_likely_home,
    eligible_categories,
    home_daily_table,
    make_category_split,
    resolve_new_categories,
    stats_to_record,
    website_table,
)


def load_config(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def month_label(month: str) -> str:
    return pd.to_datetime(month, format="%Y-%b").strftime("%Y-%m")


def download(cfg: dict) -> None:
    raw_dir = ROOT / cfg["raw"]["dir"]
    raw_dir.mkdir(parents=True, exist_ok=True)
    for month in cfg["months"]["forecast"]:
        dest = raw_dir / cfg["raw"]["file_pattern"].format(month=month)
        url = cfg["raw"]["url_pattern"].format(month=month)
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
        size = int(urllib.request.urlopen(req, timeout=60).headers["Content-Length"])
        if dest.exists() and dest.stat().st_size == size:
            print(f"{month}: already downloaded ({size:,} bytes)")
            continue
        print(f"{month}: downloading {url} ({size / 2**30:.2f} GiB)", flush=True)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=600) as r, open(dest, "wb") as f:
            while chunk := r.read(1 << 22):
                f.write(chunk)
        if dest.stat().st_size != size:
            raise IOError(f"{month}: size mismatch after download")


def _aggregate_one(args) -> str:
    month, src, out_dir, chunksize, collect = args
    t0 = time.time()
    daily, stats, names, brands = aggregate_product_month(src, chunksize=chunksize, collect_names=collect, progress_every=10)
    daily.to_parquet(out_dir / f"product_daily_{month}.parquet", index=False)
    if collect:
        names.to_parquet(out_dir / f"names_{month}.parquet", index=False)
        brands.to_parquet(out_dir / f"brands_{month}.parquet", index=False)
    rec = stats_to_record(month, stats)
    rec["file_bytes"] = Path(src).stat().st_size
    rec["seconds"] = round(time.time() - t0)
    (out_dir / f"stats_{month}.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
    return f"{month}: {rec['raw_rows']:,} raw rows -> {len(daily):,} product-day rows in {rec['seconds']} s"


def aggregate(cfg: dict, jobs: int, months: list[str] | None) -> None:
    raw_dir = ROOT / cfg["raw"]["dir"]
    out_dir = ROOT / cfg["interim_dir"]
    out_dir.mkdir(parents=True, exist_ok=True)
    todo = []
    for month in months or cfg["months"]["forecast"]:
        if (out_dir / f"product_daily_{month}.parquet").exists() and (out_dir / f"stats_{month}.json").exists():
            print(f"{month}: aggregate exists, skipped")
            continue
        src = raw_dir / cfg["raw"]["file_pattern"].format(month=month)
        if not src.exists():
            raise FileNotFoundError(f"{src} (run the download stage first)")
        todo.append((month, src, out_dir, int(cfg["raw"]["chunksize"]), month in cfg["months"]["home"]))
    if not todo:
        return
    with ProcessPoolExecutor(max_workers=max(1, min(jobs, len(todo)))) as ex:
        for msg in ex.map(_aggregate_one, todo):
            print(msg, flush=True)


def _read_month(out_dir: Path, month: str) -> pd.DataFrame:
    return pd.read_parquet(out_dir / f"product_daily_{month}.parquet")


def build(cfg: dict) -> None:
    project = load_config(ROOT / "config" / "config.yaml")
    out_dir = ROOT / cfg["interim_dir"]
    rep = ROOT / cfg["outputs"]["reports_dir"]
    rep.mkdir(parents=True, exist_ok=True)
    home_months = cfg["months"]["home"]
    post_months = [m for m in cfg["months"]["forecast"] if m not in home_months]

    stats = pd.DataFrame([json.loads((out_dir / f"stats_{m}.json").read_text(encoding="utf-8")) for m in cfg["months"]["forecast"]])
    stats.to_csv(rep / "raw_stats_by_month.csv", index=False)

    home_daily = pd.concat([_read_month(out_dir, m) for m in home_months], ignore_index=True)
    homes = assign_home(home_daily)
    homes.to_parquet(out_dir / "product_home.parquet", index=False)
    names = pd.concat([pd.read_parquet(out_dir / f"names_{m}.parquet") for m in home_months]).groupby(["category_id", "category_code"], as_index=False)["events"].sum()
    brands = pd.concat([pd.read_parquet(out_dir / f"brands_{m}.parquet") for m in home_months]).groupby(["category_id", "brand"], as_index=False)["events"].sum()
    name_table = category_name_table(names, brands, homes)
    name_of = {int(c): (None if pd.isna(k) else k) for c, k in zip(name_table["category_id"], name_table["category_code"])}
    print(f"products with a home: {len(homes):,}; home categories: {homes.home_id.nunique():,}; "
          f"share of products whose home holds all their events: {(homes.home_share == 1).mean():.3f}", flush=True)

    post = pd.concat([_read_month(out_dir, m) for m in post_months], ignore_index=True)
    resolution = resolve_new_categories(post, homes, float(cfg["new_products"]["min_home_share"]))
    resolution.sort_values("new_purchases", ascending=False).to_csv(rep / "new_category_resolution.csv", index=False, float_format="%.4f")

    attributed = pd.concat([
        attribute_to_home(home_daily, homes, None),
        attribute_to_home(post, homes, resolution),
    ], ignore_index=True)
    cov = coverage_by_month(attributed)
    cov.to_csv(rep / "coverage_by_month.csv", index=False)
    print(cov[["month", "purchase_total", "purchase_home_pct", "purchase_inherited_pct", "purchase_dropped_pct"]].to_string(index=False), flush=True)

    kept = attributed.assign(month=attributed.date.str.slice(0, 7)).groupby("month")[["views", "cart", "purchase"]].sum()
    for _, s in stats.iterrows():
        k = kept.loc[month_label(s["month"])]
        assert (k["views"], k["cart"], k["purchase"]) == (s["kept_view"], s["kept_cart"], s["kept_purchase"]), s["month"]

    daily = home_daily_table(attributed, name_of)
    elig_cfg = cfg["eligibility"]
    daily = daily[(daily.date >= elig_cfg["start"]) & (daily.date <= elig_cfg["end"])]
    daily.to_csv(ROOT / cfg["outputs"]["daily"], index=False)

    post_attr = attributed[attributed.date >= month_label(post_months[0])]
    dropped = dropped_by_likely_home(resolution, post_attr)

    def eligible_for(day_table, drop_table):
        ids = eligible_categories(day_table, elig_cfg["start"], elig_cfg["end"], elig_cfg["dev_start"], elig_cfg["dev_end"],
                                  int(elig_cfg["min_dev_purchases"]), bool(elig_cfg["require_every_day"]))
        cap = elig_cfg.get("max_dropped_share")
        if cap is not None:
            too_many = set(drop_table.loc[drop_table.dropped_share_est > float(cap), "category_id"])
            ids = [c for c in ids if c not in too_many]
        return ids

    eligible = eligible_for(daily, dropped)
    dropped["eligible"] = dropped["category_id"].isin(set(eligible))
    dropped["category_code"] = dropped["category_id"].map(lambda c: name_of.get(int(c)))
    dropped.sort_values("dropped_share_est", ascending=False).to_csv(rep / "dropped_share_by_category.csv", index=False, float_format="%.4f")

    sens = []
    for thr in cfg["new_products"].get("sensitivity", [0.7, 0.8, 0.9]):
        res_t = resolve_new_categories(post, homes, float(thr))
        att_t = attribute_to_home(post, homes, res_t)
        p = att_t.groupby("source")["purchase"].sum()
        day_t = pd.concat([daily[daily.date < month_label(post_months[0])], home_daily_table(att_t, name_of)], ignore_index=True)
        day_t = day_t[(day_t.date >= elig_cfg["start"]) & (day_t.date <= elig_cfg["end"])]
        el_t = eligible_for(day_t, dropped_by_likely_home(res_t, att_t))
        sens.append({"min_home_share": thr, "post_purchases": int(p.sum()),
                     "post_inherited_pct": round(p.get("inherited", 0) / p.sum(), 4),
                     "post_dropped_pct": round(p.get("dropped", 0) / p.sum(), 4),
                     "eligible_categories": len(el_t), "same_eligible_as_main": set(el_t) == set(eligible)})
    sens = pd.DataFrame(sens)
    sens.to_csv(rep / "threshold_sensitivity.csv", index=False)
    print(sens.to_string(index=False), flush=True)
    variants = project["m3"]["sources"]["multi_store"]["variants"]
    split = make_category_split(eligible, variants["10"]["selected_ids"], variants["20"]["selected_ids"],
                                int(cfg["split"]["seed"]), float(cfg["split"]["held_out_fraction"]))
    split = {"days": len(pd.date_range(elig_cfg["start"], elig_cfg["end"])), **split}
    (ROOT / cfg["outputs"]["split"]).write_text(json.dumps(split, indent=1), encoding="utf-8")

    share = daily.groupby("category_id")["purchase"].sum()
    share = share / share.sum()
    name_table["purchase_share"] = name_table["category_id"].map(share).fillna(0.0)
    name_table["eligible"] = name_table["category_id"].isin(set(eligible))
    held, g20 = set(split["held_out"]), set(split["g20"])
    name_table["split"] = [
        ("g20" if c in g20 else "held_out" if c in held else "seen") if e else "-"
        for c, e in zip(name_table["category_id"], name_table["eligible"])
    ]
    name_table = name_table.sort_values("purchase_share", ascending=False)
    name_table.to_csv(ROOT / cfg["outputs"]["category_names"], index=False, float_format="%.6f")
    web = website_table(name_table, share, split)
    web.to_csv(ROOT / cfg["outputs"]["website_categories"], index=False, float_format="%.6f")

    d = daily.assign(month=daily.date.str.slice(0, 7))
    monthly = d.groupby(["category_id", "month"])["purchase"].sum().unstack(fill_value=0)
    ndays = d.groupby("month")["date"].nunique()
    per_day = monthly / ndays
    top30 = per_day.sort_values(per_day.columns[1], ascending=False).head(30).round(1)
    top30["dec_over_nov"] = (top30["2019-12"] / top30["2019-11"].where(top30["2019-11"] > 0)).round(2)
    top30["flag_outside_0.33_3"] = ~top30["dec_over_nov"].between(0.33, 3)
    top30.insert(0, "category_code", top30.index.map(lambda c: name_of.get(int(c))))
    top30.reset_index().to_csv(rep / "continuity_top30.csv", index=False)

    old_daily_path = ROOT / "data/processed/daily_groups_5m.csv"
    old_names_path = ROOT / "data/processed/categories_317_with_names.csv"
    if not (old_daily_path.exists() and old_names_path.exists()):
        print("legacy 9000xxx files not found; old_vs_new_grouping.csv not regenerated", flush=True)
    else:
        raw_purchases = int(stats["kept_purchase"].sum())
        old_daily = pd.read_csv(old_daily_path, dtype={"category_id": str})
        old_names = pd.read_csv(old_names_path, dtype={"category_id": str}, keep_default_na=False)
        old_named = set(old_names.loc[(old_names.code != "") & (old_names.code != "(unnamed)"), "category_id"])
        old_mixed = int(old_names.code.str.contains("|", regex=False).sum())
        old_p = old_daily.groupby("category_id").purchase.sum()
        new_e = daily[daily.category_id.isin(set(eligible))]
        new_p = new_e.groupby("category_id").purchase.sum()
        named_new = set(name_table.loc[name_table.category_code.notna(), "category_id"])
        comp = pd.DataFrame([
            {"grouping": "linked_ids_9000xxx (legacy)", "eligible_categories": old_daily.category_id.nunique(),
             "named_categories": len(set(old_p.index) & old_named),
             "named_purchase_share": round(old_p[old_p.index.isin(old_named)].sum() / old_p.sum(), 4),
             "mixed_name_categories": old_mixed,
             "eligible_purchases_share_of_raw": round(old_p.sum() / raw_purchases, 4)},
            {"grouping": "product_home (new)", "eligible_categories": len(eligible),
             "named_categories": len(set(new_p.index) & named_new),
             "named_purchase_share": round(new_p[new_p.index.isin(named_new)].sum() / new_p.sum(), 4),
             "mixed_name_categories": 0,
             "eligible_purchases_share_of_raw": round(new_p.sum() / raw_purchases, 4)},
        ])
        comp.to_csv(rep / "old_vs_new_grouping.csv", index=False)
        print(comp.to_string(index=False), flush=True)
    print({k: len(v) for k, v in split.items() if isinstance(v, list)}, flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["download", "aggregate", "build"])
    ap.add_argument("--config", type=Path, default=ROOT / "config" / "product_home.yaml")
    ap.add_argument("--jobs", type=int, default=3, help="parallel months in the aggregate stage")
    ap.add_argument("--months", nargs="+", default=None, help="restrict the aggregate stage to these months")
    args = ap.parse_args()
    cfg = load_config(args.config)
    {"download": lambda: download(cfg),
     "aggregate": lambda: aggregate(cfg, args.jobs, args.months),
     "build": lambda: build(cfg)}[args.stage]()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
