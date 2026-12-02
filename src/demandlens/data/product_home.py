from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

from demandlens.data.loader import CONTRACT_EVENTS

RAW_COLUMNS = ["event_time", "event_type", "product_id", "category_id", "category_code", "brand"]
COUNT_COLUMNS = ["views", "cart", "purchase"]
PRODUCT_DAILY_COLUMNS = ["date", "product_id", "category_id"] + COUNT_COLUMNS
DAILY_COLUMNS = ["date", "category_id", "category_code"] + COUNT_COLUMNS
_EVENT_TO_COLUMN = {"view": "views", "cart": "cart", "purchase": "purchase"}


def empty_stats() -> Dict:
    return {
        "raw_rows": 0,
        "kept_rows": 0,
        "event_counts": Counter(),
        "kept_counts": Counter(),
        "invalid_date_rows": 0,
        "invalid_category_rows": 0,
        "invalid_product_rows": 0,
    }


def aggregate_product_chunk(
    chunk: pd.DataFrame,
    stats: Dict,
    names: Optional[Counter] = None,
    brands: Optional[Counter] = None,
) -> pd.DataFrame:
    event_type = chunk["event_type"].astype("string").str.strip().str.lower().fillna("<MISSING>")
    stats["raw_rows"] += len(chunk)
    stats["event_counts"].update(event_type.value_counts().to_dict())

    date_str = chunk["event_time"].astype("string").str.slice(0, 10)
    valid_date = pd.to_datetime(date_str, format="%Y-%m-%d", errors="coerce").notna()
    category_id = pd.to_numeric(chunk["category_id"], errors="coerce")
    product_id = pd.to_numeric(chunk["product_id"], errors="coerce")

    bad_date = ~valid_date
    bad_cat = valid_date & category_id.isna()
    bad_prod = valid_date & category_id.notna() & product_id.isna()
    stats["invalid_date_rows"] += int(bad_date.sum())
    stats["invalid_category_rows"] += int(bad_cat.sum())
    stats["invalid_product_rows"] += int(bad_prod.sum())

    keep = valid_date & category_id.notna() & product_id.notna() & event_type.isin(CONTRACT_EVENTS)
    stats["kept_rows"] += int(keep.sum())
    stats["kept_counts"].update(event_type[keep].value_counts().to_dict())
    if not keep.any():
        return pd.DataFrame({c: pd.Series(dtype="int64") for c in PRODUCT_DAILY_COLUMNS}).astype({"date": "string"})

    work = pd.DataFrame({
        "date": date_str[keep],
        "product_id": product_id[keep].astype("int64"),
        "category_id": category_id[keep].astype("int64"),
        "event_type": event_type[keep],
    })
    if names is not None:
        codes = chunk.loc[keep, "category_code"].astype("string")
        has = codes.notna()
        if has.any():
            names.update(Counter(zip(work.loc[has, "category_id"], codes[has])))
    if brands is not None:
        brand = chunk.loc[keep, "brand"].astype("string").str.strip().str.lower()
        has = brand.notna() & (brand != "")
        if has.any():
            brands.update(Counter(zip(work.loc[has, "category_id"], brand[has])))

    partial = (
        work.groupby(["date", "product_id", "category_id", "event_type"]).size()
        .unstack("event_type")
        .reindex(columns=list(CONTRACT_EVENTS), fill_value=0)
        .fillna(0)
        .rename(columns=_EVENT_TO_COLUMN)
        .reset_index()
    )
    partial[COUNT_COLUMNS] = partial[COUNT_COLUMNS].astype("int64")
    return partial[PRODUCT_DAILY_COLUMNS]


def combine_partials(partials: Iterable[pd.DataFrame]) -> pd.DataFrame:
    parts = [p for p in partials if len(p)]
    if not parts:
        return pd.DataFrame({c: pd.Series(dtype="int64") for c in PRODUCT_DAILY_COLUMNS})
    out = (
        pd.concat(parts, ignore_index=True)
        .groupby(["date", "product_id", "category_id"], as_index=False)[COUNT_COLUMNS].sum()
    )
    out[COUNT_COLUMNS] = out[COUNT_COLUMNS].astype("int64")
    return out.sort_values(["date", "category_id", "product_id"], ignore_index=True)


def aggregate_product_month(
    path: str | Path,
    chunksize: int = 2_000_000,
    collect_names: bool = False,
    progress_every: Optional[int] = None,
) -> Tuple[pd.DataFrame, Dict, Optional[pd.DataFrame], Optional[pd.DataFrame]]:
    stats = empty_stats()
    names: Optional[Counter] = Counter() if collect_names else None
    brands: Optional[Counter] = Counter() if collect_names else None
    partials: List[pd.DataFrame] = []
    reader = pd.read_csv(path, usecols=RAW_COLUMNS, dtype="string", chunksize=chunksize)
    for i, chunk in enumerate(reader, 1):
        partials.append(aggregate_product_chunk(chunk, stats, names, brands))
        if len(partials) >= 8:
            partials = [combine_partials(partials)]
        if progress_every and i % progress_every == 0:
            print(f"    {Path(path).name}: {i} chunks / {stats['raw_rows']:,} rows", flush=True)
    daily = combine_partials(partials)
    names_df = brands_df = None
    if collect_names:
        names_df = pd.DataFrame(
            [(c, k, n) for (c, k), n in names.items()], columns=["category_id", "category_code", "events"]
        )
        brands_df = pd.DataFrame(
            [(c, b, n) for (c, b), n in brands.items()], columns=["category_id", "brand", "events"]
        )
    return daily, stats, names_df, brands_df


def stats_to_record(month: str, stats: Dict) -> Dict:
    rec = {
        "month": month,
        "raw_rows": int(stats["raw_rows"]),
        "kept_rows": int(stats["kept_rows"]),
        "invalid_date_rows": int(stats["invalid_date_rows"]),
        "invalid_category_rows": int(stats["invalid_category_rows"]),
        "invalid_product_rows": int(stats["invalid_product_rows"]),
    }
    for ev in CONTRACT_EVENTS:
        rec[f"raw_{ev}"] = int(stats["event_counts"].get(ev, 0))
        rec[f"kept_{ev}"] = int(stats["kept_counts"].get(ev, 0))
    rec["other_event_rows"] = int(sum(n for e, n in stats["event_counts"].items() if e not in CONTRACT_EVENTS))
    return rec


def _events(df: pd.DataFrame) -> pd.Series:
    return df["views"] + df["cart"] + df["purchase"]


def _lookup_int(keys: pd.Series, mapping: pd.Series) -> pd.Series:
    mapping = mapping.dropna()
    pos = mapping.index.get_indexer(keys.to_numpy())
    values = mapping.to_numpy(dtype="int64")[np.where(pos >= 0, pos, 0)] if len(mapping) else np.zeros(len(keys), dtype="int64")
    arr = pd.arrays.IntegerArray(values.astype("int64"), pos < 0)
    return pd.Series(arr, index=keys.index)


def assign_home(home_daily: pd.DataFrame) -> pd.DataFrame:
    tot = home_daily.groupby(["product_id", "category_id"], as_index=False)[COUNT_COLUMNS].sum()
    tot["events"] = _events(tot)
    tot = tot.sort_values(
        ["product_id", "events", "purchase", "category_id"], ascending=[True, False, False, True]
    )
    per_product = tot.groupby("product_id")["events"].sum()
    best = tot.drop_duplicates("product_id", keep="first")
    out = pd.DataFrame({
        "product_id": best["product_id"].to_numpy(),
        "home_id": best["category_id"].to_numpy(),
        "home_events": best["events"].to_numpy(),
    })
    out["total_events"] = out["product_id"].map(per_product).to_numpy()
    out["home_share"] = out["home_events"] / out["total_events"].where(out["total_events"] > 0, 1)
    return out.reset_index(drop=True)


def resolve_new_categories(post_daily: pd.DataFrame, homes: pd.DataFrame, min_home_share: float) -> pd.DataFrame:
    home_of = homes.set_index("product_id")["home_id"]
    df = post_daily[["product_id", "category_id"] + COUNT_COLUMNS].copy()
    df["events"] = _events(df)
    df["home_id"] = _lookup_int(df["product_id"], home_of)
    known = df[df["home_id"].notna()]
    new = df[df["home_id"].isna()]

    by_home = known.groupby(["category_id", "home_id"])["events"].sum().reset_index()
    known_total = by_home.groupby("category_id")["events"].sum()
    top = by_home.sort_values(["category_id", "events", "home_id"], ascending=[True, False, True]).drop_duplicates("category_id")
    top = top.set_index("category_id")

    cats = pd.Index(sorted(set(df["category_id"])), name="category_id")
    res = pd.DataFrame(index=cats)
    res["known_events"] = known_total.reindex(cats).fillna(0).astype("int64")
    res["new_events"] = new.groupby("category_id")["events"].sum().reindex(cats).fillna(0).astype("int64")
    res["new_purchases"] = new.groupby("category_id")["purchase"].sum().reindex(cats).fillna(0).astype("int64")
    res["n_new_products"] = new.groupby("category_id")["product_id"].nunique().reindex(cats).fillna(0).astype("int64")
    res["top_home"] = _lookup_int(pd.Series(cats, index=cats), top["home_id"])
    res["top_home_share"] = (top["events"].reindex(cats) / res["known_events"].where(res["known_events"] > 0)).fillna(0.0)
    res["assigned_home"] = res["top_home"].where(res["top_home_share"] >= min_home_share).astype("Int64")
    return res.reset_index()


def attribute_to_home(product_daily: pd.DataFrame, homes: pd.DataFrame, resolution: Optional[pd.DataFrame]) -> pd.DataFrame:
    out = product_daily.copy()
    out["home_id"] = _lookup_int(out["product_id"], homes.set_index("product_id")["home_id"])
    out["source"] = np.where(out["home_id"].notna(), "home", "dropped")
    if resolution is not None and len(resolution):
        inherit = resolution.dropna(subset=["assigned_home"]).set_index("category_id")["assigned_home"]
        missing = out["home_id"].isna()
        inherited = _lookup_int(out.loc[missing, "category_id"], inherit)
        out.loc[missing, "home_id"] = inherited
        out.loc[missing & out["home_id"].notna(), "source"] = "inherited"
    return out


def home_daily_table(attributed: pd.DataFrame, names: Dict[int, Optional[str]]) -> pd.DataFrame:
    kept = attributed[attributed["home_id"].notna()]
    daily = kept.groupby(["date", "home_id"], as_index=False)[COUNT_COLUMNS].sum()
    daily = daily.rename(columns={"home_id": "category_id"})
    daily["category_id"] = daily["category_id"].astype("int64")
    daily["category_code"] = daily["category_id"].map(names)
    daily[COUNT_COLUMNS] = daily[COUNT_COLUMNS].astype("int64")
    daily["category_id"] = daily["category_id"].astype(str)
    return daily[DAILY_COLUMNS].sort_values(["date", "category_id"], ignore_index=True)


def coverage_by_month(attributed: pd.DataFrame) -> pd.DataFrame:
    df = attributed.copy()
    df["month"] = df["date"].astype(str).str.slice(0, 7)
    df["events"] = _events(df)
    piv = df.pivot_table(index="month", columns="source", values=["events", "purchase"], aggfunc="sum", fill_value=0)
    out = pd.DataFrame(index=piv.index)
    for metric in ("events", "purchase"):
        total = piv[metric].sum(axis=1)
        out[f"{metric}_total"] = total
        for src in ("home", "inherited", "dropped"):
            val = piv[metric][src] if src in piv[metric].columns else 0
            out[f"{metric}_{src}"] = val
            out[f"{metric}_{src}_pct"] = (val / total.where(total > 0)).round(4)
    return out.reset_index()


def dropped_by_likely_home(resolution: pd.DataFrame, attributed_post: pd.DataFrame) -> pd.DataFrame:
    kept = attributed_post[attributed_post["home_id"].notna()].groupby("home_id")["purchase"].sum()
    drop = resolution[resolution["assigned_home"].isna() & resolution["top_home"].notna()]
    dropped = drop.groupby("top_home")["new_purchases"].sum()
    homes = kept.index.union(dropped.index)
    out = pd.DataFrame(index=pd.Index(homes, name="category_id"))
    out["post_purchases_kept"] = kept.reindex(homes).fillna(0).astype("int64")
    out["post_purchases_dropped_est"] = dropped.reindex(homes).fillna(0).astype("int64")
    tot = out["post_purchases_kept"] + out["post_purchases_dropped_est"]
    out["dropped_share_est"] = (out["post_purchases_dropped_est"] / tot.where(tot > 0)).fillna(0.0)
    out = out.reset_index()
    out["category_id"] = out["category_id"].astype("int64").astype(str)
    return out


def category_name_table(names: pd.DataFrame, brands: pd.DataFrame, homes: pd.DataFrame, top_n_brands: int = 3) -> pd.DataFrame:
    cats = pd.Index(sorted(set(homes["home_id"])), name="category_id")
    out = pd.DataFrame(index=cats)
    if len(names):
        best = names.sort_values(["category_id", "events", "category_code"], ascending=[True, False, True]).drop_duplicates("category_id")
        out["category_code"] = best.set_index("category_id")["category_code"].reindex(cats)
        n_codes = names.groupby("category_id")["category_code"].nunique()
        out["n_codes_seen"] = n_codes.reindex(cats).fillna(0).astype(int)
    else:
        out["category_code"] = pd.NA
        out["n_codes_seen"] = 0
    if len(brands):
        b = brands.sort_values(["category_id", "events", "brand"], ascending=[True, False, True])
        top = b.groupby("category_id")["brand"].apply(lambda s: ", ".join(s.head(top_n_brands)))
        out["top_brands"] = top.reindex(cats)
    else:
        out["top_brands"] = pd.NA
    out["n_products"] = homes.groupby("home_id")["product_id"].size().reindex(cats).fillna(0).astype(int)
    code = out["category_code"].astype("string")
    out["top"] = code.str.split(".").str[0]
    out["l2"] = code.str.split(".").str[:2].str.join(".")
    out = out.reset_index()
    out["category_id"] = out["category_id"].astype(str)
    return out


def eligible_categories(daily: pd.DataFrame, start: str, end: str, dev_start: str, dev_end: str,
                        min_dev_purchases: int, require_every_day: bool = True) -> List[str]:
    d = daily[(daily["date"] >= start) & (daily["date"] <= end)]
    n_days = len(pd.date_range(start, end, freq="D"))
    obs = d.groupby("category_id")["date"].nunique()
    dev = d[(d["date"] >= dev_start) & (d["date"] <= dev_end)].groupby("category_id")["purchase"].sum()
    ok = obs.index if not require_every_day else obs.index[obs == n_days]
    return sorted((c for c in ok if dev.get(c, 0) >= min_dev_purchases), key=int)


def make_category_split(eligible: List[str], g10: Iterable[str], g20: Iterable[str], seed: int = 42,
                        held_out_fraction: float = 0.3) -> Dict:
    elig = list(eligible)
    s = set(elig)
    g10 = sorted((c for c in set(g10) if c in s), key=int)
    g20 = sorted((c for c in set(g20) if c in s), key=int)
    pool = sorted(s - set(g20), key=int)
    rng = np.random.default_rng(seed)
    size = min(round(held_out_fraction * len(elig)), len(pool))
    held = sorted(rng.choice(pool, size=size, replace=False).tolist(), key=int) if size else []
    seen = sorted(s - set(held), key=int)
    return {"eligible": elig, "g10": g10, "g20": g20, "held_out": held, "seen": seen}


def display_name(code: Optional[str], brands: Optional[str], category_id: str) -> str:
    if isinstance(code, str) and code:
        parts = code.split(".")
        leaf = parts[-1].replace("_", " ").strip().capitalize()
        return f"{leaf} ({parts[0]})" if len(parts) > 1 else leaf
    tail = str(category_id)[-6:]
    if isinstance(brands, str) and brands:
        return f"Unnamed category {tail} (brands: {brands})"
    return f"Unnamed category {tail}"


def website_table(names: pd.DataFrame, share: pd.Series, split: Dict) -> pd.DataFrame:
    elig = set(split["eligible"])
    t = names[names["category_id"].isin(elig)].copy()
    t["display_name"] = [display_name(c, b, i) for c, b, i in zip(t["category_code"], t["top_brands"], t["category_id"])]
    dup = t["display_name"].duplicated(keep=False)
    t.loc[dup, "display_name"] = t.loc[dup, "display_name"] + " #" + t.loc[dup, "category_id"].str[-4:]
    t["purchase_share"] = t["category_id"].map(share).fillna(0.0)
    held = set(split["held_out"])
    g20 = set(split["g20"])
    t["split"] = np.where(t["category_id"].isin(g20), "g20", np.where(t["category_id"].isin(held), "held_out", "seen"))
    t["has_name"] = t["category_code"].notna() & (t["category_code"].astype("string") != "")
    t = t.sort_values("purchase_share", ascending=False)
    return t[["category_id", "display_name", "category_code", "top_brands", "purchase_share", "split", "has_name"]].reset_index(drop=True)
