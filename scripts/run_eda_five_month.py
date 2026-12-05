from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
BLUE, ORANGE = "#257de0", "#f47230"
TEXT, MUTED, GRID = "#1f1f1f", "#6b6b6b", "#e6e6e6"
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

plt.rcParams.update({
    "axes.edgecolor": MUTED, "axes.labelcolor": TEXT, "xtick.color": MUTED,
    "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.axisbelow": True, "axes.titlesize": 12, "axes.titleweight": "bold", "font.size": 10,
})


def load():
    cfg = yaml.safe_load((ROOT / "config/product_home.yaml").read_text(encoding="utf-8"))
    split = json.loads((ROOT / cfg["outputs"]["split"]).read_text(encoding="utf-8"))
    daily = pd.read_csv(ROOT / cfg["outputs"]["daily"], dtype={"category_id": str},
                        parse_dates=["date"])
    daily = daily[daily.category_id.isin(set(split["eligible"]))]
    names = pd.read_csv(ROOT / cfg["outputs"]["website_categories"], dtype={"category_id": str})
    events = pd.read_csv(ROOT / cfg["outputs"]["reports_dir"] / "site_events.csv",
                         parse_dates=["date"])
    return cfg, daily, names, events


def save(fig, out_dir: Path, name: str) -> None:
    fig.tight_layout()
    fig.savefig(out_dir / name, dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def period_label(daily) -> str:
    return f"{daily.date.min():%b %Y} - {daily.date.max():%b %Y}, {daily.category_id.nunique()} eligible categories"


def _short(name: str, cid: str, width: int = 34) -> str:
    if name.startswith("Unnamed"):
        return f"id:{cid[-6:]}"
    return name if len(name) <= width else name[: width - 1] + "\u2026"


def plot_concentration(daily, names, out_dir):
    tot = daily.groupby("category_id").purchase.sum().sort_values(ascending=False)
    share = tot / tot.sum() * 100
    top = share.head(20)
    label = names.set_index("category_id").display_name
    labels = [_short(str(label.get(c, c)), c) for c in top.index]
    cum = share.cumsum().head(20)

    fig, ax = plt.subplots(figsize=(10, 5.5))
    x = np.arange(len(top))
    ax.bar(x, top.values, color=BLUE, width=0.7, label="Share of purchases")
    ax.plot(x, cum.values, color=ORANGE, marker="o", markersize=5, lw=2,
            label="Cumulative share")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=55, ha="right", fontsize=8)
    ax.set_ylabel("Share of eligible-category purchases (%)")
    ax.set_ylim(0, 105)
    ax.set_title("Category concentration: top 20 of 427 categories")
    ax.annotate(f"Top 20: {cum.iloc[-1]:.1f}%", (x[-1], cum.iloc[-1]), xytext=(-10, 8),
                textcoords="offset points", ha="right", color=TEXT, fontsize=9)
    ax.annotate(f"{top.iloc[0]:.1f}%", (0, top.iloc[0]), xytext=(0, 3),
                textcoords="offset points", ha="center", color=TEXT, fontsize=9)
    ax.legend(loc="center right", frameon=False)
    fig.text(0.01, 0.005, period_label(daily), color=MUTED, fontsize=8)
    save(fig, out_dir, "eda_category_concentration.png")


def plot_zero_purchase(daily, outage_days, out_dir):
    d = daily[~daily.date.isin(outage_days)]
    n_days = d.date.nunique()
    zero = (d.purchase == 0).groupby(d.category_id).mean() * 100
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.hist(zero.values, bins=np.arange(0, 102.5, 5), color=BLUE,
            edgecolor="white", linewidth=2)
    med = zero.median()
    ax.axvline(med, color=ORANGE, lw=2)
    ax.annotate(f"Median {med:.1f}%", (med, ax.get_ylim()[1] * 0.92), xytext=(6, 0),
                textcoords="offset points", color=TEXT, fontsize=9)
    ax.set_xlabel("Days with zero purchases (%)")
    ax.set_ylabel("Number of categories")
    ax.set_title("Zero-purchase days per category")
    fig.text(0.01, 0.005, f"{period_label(daily)}; {n_days} days, outage days excluded",
             color=MUTED, fontsize=8)
    save(fig, out_dir, "eda_zero_purchase.png")


def plot_weekday(daily, outage_days, out_dir):
    d = daily[~daily.date.isin(outage_days)]
    per_day = d.groupby("date")[["purchase", "cart"]].sum()
    wk = per_day.groupby(per_day.index.weekday).mean()
    fig, ax = plt.subplots(figsize=(9, 5))
    x = np.arange(7)
    ax.plot(x, wk.cart.values, color=BLUE, marker="o", markersize=7, lw=2, label="Cart")
    ax.plot(x, wk.purchase.values, color=ORANGE, marker="o", markersize=7, lw=2,
            label="Purchase")
    ax.set_xticks(x)
    ax.set_xticklabels(WEEKDAYS)
    ax.set_ylim(0, None)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_ylabel("Mean daily events")
    ax.set_title("Weekday effect")
    ax.legend(frameon=False)
    fig.text(0.01, 0.005, f"{period_label(daily)}; outage days excluded",
             color=MUTED, fontsize=8)
    save(fig, out_dir, "eda_weekday.png")


def plot_trend(cfg, daily, events, out_dir):
    m = cfg["modelling"]
    s = daily.groupby("date").purchase.sum()
    fig, ax = plt.subplots(figsize=(12, 5))
    cv0 = pd.Timestamp(m["cv_origins_start"]) + timedelta(days=1)
    cv1 = pd.Timestamp(m["cv_origins_end"]) + timedelta(days=7)
    t0 = pd.Timestamp(m["test_origins"][0]) + timedelta(days=1)
    t1 = pd.Timestamp(m["test_origins"][-1]) + timedelta(days=7)
    ax.axvspan(cv0, cv1 + timedelta(hours=12), color="#eef4fc", lw=0)
    ax.axvspan(t0 - timedelta(hours=12), t1 + timedelta(hours=12), color="#fdf0e8", lw=0)
    top = s.max() * 1.08
    ax.text(cv0 + (cv1 - cv0) / 2, top, "Validation target weeks", ha="center",
            va="top", color=MUTED, fontsize=9)
    ax.text(t0 + (t1 - t0) / 2, top, "Test target weeks", ha="center", va="top",
            color=MUTED, fontsize=9)
    ax.plot(s.index, s.values, color=BLUE, lw=2)
    promo = events[events.promo].date
    ax.scatter(promo, s.reindex(promo).values, color=ORANGE, s=36, zorder=3,
               edgecolor="white", linewidth=1.5, label="Detected promotion day")
    outage = sorted(events[events.purchase_outage].date)
    starts = [d for d in outage if d - timedelta(days=1) not in set(outage)]
    for d in starts:
        ax.annotate("outage", (d, 0), xytext=(-6, 10), textcoords="offset points",
                    ha="right", color=MUTED, fontsize=8)
    ax.set_ylim(0, top * 1.02)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_minor_locator(mdates.WeekdayLocator(byweekday=mdates.SA))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.set_ylabel("Purchase events per day")
    ax.set_title("Daily purchases, October 2019 - February 2020")
    ax.legend(loc="upper left", frameon=False)
    fig.text(0.01, 0.005, period_label(daily) + "; raw counts, outage days not imputed",
             color=MUTED, fontsize=8)
    save(fig, out_dir, "eda_trend.png")


def plot_funnel(daily, out_dir):
    vals = [daily.views.sum(), daily.cart.sum(), daily.purchase.sum()]
    stages = ["View", "Cart", "Purchase"]
    fig, ax = plt.subplots(figsize=(9, 4.5))
    y = np.arange(3)[::-1]
    ax.barh(y, vals, color=BLUE, height=0.55)
    ax.set_xscale("log")
    ax.set_xlim(vals[2] / 3, vals[0] * 40)
    ax.set_yticks(y)
    ax.set_yticklabels(stages)
    ax.grid(axis="y", visible=False)
    notes = ["", f" ({vals[1] / vals[0] * 100:.1f}% of views)",
             f" ({vals[2] / vals[1] * 100:.1f}% of carts, {vals[2] / vals[0] * 100:.2f}% of views)"]
    for yi, v, n in zip(y, vals, notes):
        ax.annotate(f"{v:,}{n}", (v, yi), xytext=(6, 0), textcoords="offset points",
                    va="center", color=TEXT, fontsize=9)
    ax.set_xlabel("Total events (log scale)")
    ax.set_title("View -> cart -> purchase funnel")
    fig.text(0.01, 0.005, period_label(daily), color=MUTED, fontsize=8)
    save(fig, out_dir, "eda_funnel.png")


def main() -> None:
    cfg, daily, names, events = load()
    out_dir = ROOT / "reports" / "figures"
    out_dir.mkdir(parents=True, exist_ok=True)
    outage = set(events[events.purchase_outage].date)
    print(f"[eda] rows={len(daily)} categories={daily.category_id.nunique()} "
          f"days={daily.date.nunique()} {daily.date.min():%Y-%m-%d}..{daily.date.max():%Y-%m-%d}")
    plot_concentration(daily, names, out_dir)
    plot_zero_purchase(daily, outage, out_dir)
    plot_weekday(daily, outage, out_dir)
    plot_trend(cfg, daily, events, out_dir)
    plot_funnel(daily, out_dir)
    print(f"[figures written to] {out_dir}")


if __name__ == "__main__":
    main()
