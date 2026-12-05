from datetime import timedelta

import numpy as np
import pandas as pd

from ..data.quality import parse_day

EVENT_FEATURES = [
    "ev_target_promo_days",
    "ev_target_season_days",
    "ev_input_promo_days_last7",
    "ev_input_promo_days_prev7",
]


def site_totals(daily_rows):
    df = pd.DataFrame(daily_rows)
    for col in ("views", "cart", "purchase"):
        df[col] = pd.to_numeric(df[col])
    return df.groupby("date")[["views", "cart", "purchase"]].sum().sort_index()


def detect_site_events(daily_rows, window=15, promo_view_ratio=1.2, promo_purchase_ratio=1.3, outage_purchase_ratio=0.2, outage_view_floor=0.6, min_periods=5):
    site = site_totals(daily_rows)
    ref_p = site["purchase"].rolling(window, min_periods=min_periods).median().shift(1)
    ref_v = site["views"].rolling(window, min_periods=min_periods).median().shift(1)
    p_ratio = site["purchase"] / ref_p
    v_ratio = site["views"] / ref_v
    outage = (p_ratio < outage_purchase_ratio) & (v_ratio >= outage_view_floor)
    promo = ((v_ratio >= promo_view_ratio) | (p_ratio >= promo_purchase_ratio)) & ~((p_ratio < outage_purchase_ratio) & (v_ratio < promo_view_ratio))
    table = pd.DataFrame({"purchase_ratio": p_ratio, "view_ratio": v_ratio, "promo": promo, "purchase_outage": outage, "has_reference": ref_p.notna() & ref_v.notna()})
    return {
        "promo_days": sorted(table.index[table["promo"]]),
        "outage_days": sorted(table.index[table["purchase_outage"]]),
        "table": table,
    }


EVENT_SETS = {
    "none": [],
    "input": ["ev_input_promo_days_last7", "ev_input_promo_days_prev7"],
    "all": ["ev_target_promo_days", "ev_input_promo_days_last7", "ev_input_promo_days_prev7"],
}


def impute_outage_purchases(daily_rows, outage_days, days_before=7):
    df = pd.DataFrame(daily_rows)
    for c in ("views", "cart", "purchase"):
        df[c] = df[c].astype(float)
    df["d"] = pd.to_datetime(df.date)
    outage = set(outage_days)
    out = []
    for _, g in df.groupby("category_id"):
        g = g.sort_values("d").copy()
        ok = ~g.date.isin(outage)
        for i in np.where(~ok.to_numpy())[0]:
            day = g.d.iloc[i]
            near = g[ok & (g.d >= day - pd.Timedelta(days=days_before)) & (g.d < day)]
            rate = near.purchase.sum() / near.views.sum() if near.views.sum() else 0.0
            g.iloc[i, g.columns.get_loc("purchase")] = round(g.views.iloc[i] * rate)
        out.append(g)
    df = pd.concat(out)
    for c in ("views", "cart", "purchase"):
        df[c] = df[c].astype(int).astype(str)
    return df.drop(columns="d").to_dict("records")


def drop_days(daily_rows, days):
    days = set(days)
    return [r for r in daily_rows if r["date"] not in days]


def _count(days, start, end):
    n = 0
    day = start
    while day <= end:
        if day.isoformat() in days:
            n += 1
        day += timedelta(days=1)
    return n


def add_event_features(rows, events):
    promo = set(events.get("promo_days", []))
    season = set(events.get("season_days", []))
    out = []
    for r in rows:
        origin = parse_day(r["input_end_date"])
        start = parse_day(r["input_start_date"])
        t0 = parse_day(r["target_start_date"])
        t1 = parse_day(r["target_end_date"])
        prev_end = origin - timedelta(days=7)
        prev_start = max(origin - timedelta(days=13), start)
        extra = {
            "ev_target_promo_days": _count(promo, t0, t1),
            "ev_target_season_days": _count(season, t0, t1),
            "ev_input_promo_days_last7": _count(promo, max(origin - timedelta(days=6), start), origin),
            "ev_input_promo_days_prev7": _count(promo, prev_start, prev_end) if prev_start <= prev_end else 0,
        }
        out.append({**r, **extra})
    return out
