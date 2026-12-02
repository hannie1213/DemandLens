import pandas as pd
import pytest

from demandlens.data.product_home import (
    aggregate_product_chunk,
    assign_home,
    attribute_to_home,
    category_name_table,
    combine_partials,
    coverage_by_month,
    display_name,
    dropped_by_likely_home,
    eligible_categories,
    empty_stats,
    home_daily_table,
    make_category_split,
    resolve_new_categories,
)


def _pd(rows):
    return pd.DataFrame(rows, columns=["date", "product_id", "category_id", "views", "cart", "purchase"])


def test_aggregate_chunk_counts_and_exclusions():
    raw = pd.DataFrame({
        "event_time": ["2019-10-01 10:00:00 UTC", "2019-10-01 11:00:00 UTC", "2019-10-01 12:00:00 UTC",
                       "bad", "2019-10-02 00:00:00 UTC", "2019-10-02 00:00:00 UTC"],
        "event_type": ["view", "purchase", "remove_from_cart", "view", "cart", "view"],
        "product_id": ["1", "1", "1", "1", "2", None],
        "category_id": ["10", "10", "10", "10", "20", "20"],
        "category_code": ["a.b", "a.b", None, None, None, None],
        "brand": ["x", "x", None, None, "y", None],
    }, dtype="string")
    stats = empty_stats()
    from collections import Counter
    names, brands = Counter(), Counter()
    out = aggregate_product_chunk(raw, stats, names, brands)
    assert stats["raw_rows"] == 6
    assert stats["invalid_date_rows"] == 1
    assert stats["invalid_product_rows"] == 1
    assert stats["kept_rows"] == 3
    row = out[(out.product_id == 1)].iloc[0]
    assert (row.views, row.cart, row.purchase) == (1, 0, 1)
    assert names[(10, "a.b")] == 2
    assert brands[(20, "y")] == 1


def test_combine_partials_sums_duplicates():
    a = _pd([("2019-10-01", 1, 10, 1, 0, 0)])
    b = _pd([("2019-10-01", 1, 10, 2, 1, 1)])
    out = combine_partials([a, b])
    assert len(out) == 1 and out.iloc[0][["views", "cart", "purchase"]].tolist() == [3, 1, 1]


def test_assign_home_majority_and_tie_breaks():
    d = _pd([
        ("2019-10-01", 1, 10, 5, 0, 0),
        ("2019-11-01", 1, 20, 2, 0, 0),
        ("2019-10-01", 2, 30, 2, 0, 0),
        ("2019-10-01", 2, 40, 1, 0, 1),
        ("2019-10-01", 3, 60, 1, 0, 0),
        ("2019-10-01", 3, 50, 1, 0, 0),
    ])
    h = assign_home(d).set_index("product_id")["home_id"]
    assert h[1] == 10 and h[2] == 40 and h[3] == 50


def test_resolution_threshold_and_dropped_path():
    homes = pd.DataFrame({"product_id": [1, 2, 3], "home_id": [10, 10, 20]})
    post = _pd([
        ("2019-12-01", 1, 100, 8, 0, 0),
        ("2019-12-01", 2, 100, 2, 0, 0),
        ("2019-12-01", 9, 100, 4, 0, 2),
        ("2019-12-01", 1, 200, 6, 0, 0),
        ("2019-12-01", 3, 200, 4, 0, 0),
        ("2019-12-01", 8, 200, 3, 0, 1),
    ])
    res = resolve_new_categories(post, homes, 0.8).set_index("category_id")
    assert res.loc[100, "assigned_home"] == 10
    assert pd.isna(res.loc[200, "assigned_home"])
    assert res.loc[200, "top_home_share"] == pytest.approx(0.6)

    att = attribute_to_home(post, homes, res.reset_index())
    src = att.groupby("product_id")["source"].agg(set)
    assert src[9] == {"inherited"} and src[8] == {"dropped"} and src[1] == {"home"}

    drop = dropped_by_likely_home(res.reset_index(), att).set_index("category_id")
    assert drop.loc["10", "post_purchases_dropped_est"] == 1
    assert drop.loc["10", "post_purchases_kept"] == 2
    assert drop.loc["10", "dropped_share_est"] == pytest.approx(1 / 3)

    cov = coverage_by_month(att).iloc[0]
    assert cov.purchase_total == post.purchase.sum()
    assert cov.purchase_home + cov.purchase_inherited + cov.purchase_dropped == cov.purchase_total
    assert cov.events_dropped == 4


def test_large_category_ids_survive_exactly():
    old, new = 2053013552226107603, 2232732093077520756
    homes = assign_home(_pd([("2019-10-01", 1, old, 5, 0, 1)]))
    post = _pd([
        ("2019-12-01", 1, new, 5, 0, 1),
        ("2019-12-01", 2, new, 3, 0, 1),
        ("2019-12-01", 3, new + 1, 3, 0, 1),
    ])
    res = resolve_new_categories(post, homes, 0.8)
    assert res.set_index("category_id").loc[new, "assigned_home"] == old
    att = attribute_to_home(post, homes, res)
    assert set(att["home_id"].dropna()) == {old}
    daily = home_daily_table(att, {old: "electronics.smartphone"})
    assert daily["category_id"].tolist() == [str(old)]


def test_home_daily_table_one_name_per_category_and_totals():
    homes = pd.DataFrame({"product_id": [1, 2], "home_id": [10, 20]})
    d = _pd([
        ("2019-12-01", 1, 999, 3, 1, 1),
        ("2019-12-01", 2, 999, 2, 0, 0),
        ("2019-12-02", 1, 10, 1, 0, 0),
    ])
    att = attribute_to_home(d, homes, None)
    daily = home_daily_table(att, {10: "a.b", 20: None})
    assert set(daily.category_id) == {"10", "20"}
    assert daily.groupby("category_id").category_code.nunique(dropna=False).max() == 1
    assert daily[["views", "cart", "purchase"]].sum().tolist() == [6, 1, 1]


def test_category_name_table_uses_most_frequent_code():
    names = pd.DataFrame({"category_id": [10, 10, 20], "category_code": ["a.b", "z.z", "c.d.e"], "events": [5, 1, 2]})
    brands = pd.DataFrame({"category_id": [10, 10, 10, 10], "brand": ["p", "q", "r", "s"], "events": [4, 3, 2, 1]})
    homes = pd.DataFrame({"product_id": [1, 2, 3], "home_id": [10, 10, 30]})
    t = category_name_table(names, brands, homes).set_index("category_id")
    assert t.loc["10", "category_code"] == "a.b"
    assert t.loc["10", "top_brands"] == "p, q, r"
    assert t.loc["10", "n_products"] == 2
    assert pd.isna(t.loc["30", "category_code"])


def test_eligibility_and_split():
    days = pd.date_range("2019-10-01", "2019-10-10").strftime("%Y-%m-%d")
    rows = []
    for i, d in enumerate(days):
        rows.append((d, "1", None, 10, 1, 1))
        if i != 3:
            rows.append((d, "2", None, 10, 1, 1))
        rows.append((d, "3", None, 10, 0, 0))
    daily = pd.DataFrame(rows, columns=["date", "category_id", "category_code", "views", "cart", "purchase"])
    assert eligible_categories(daily, "2019-10-01", "2019-10-10", "2019-10-01", "2019-10-10", 7) == ["1"]

    elig = [str(i) for i in range(1, 21)]
    s = make_category_split(elig, ["1", "2", "99"], ["1", "2", "3"], seed=42, held_out_fraction=0.3)
    assert s["g10"] == ["1", "2"]
    assert len(s["held_out"]) == 6
    assert not set(s["held_out"]) & set(s["g20"])
    assert set(s["held_out"]) | set(s["seen"]) == set(elig)
    assert s == make_category_split(elig, ["1", "2", "99"], ["1", "2", "3"], seed=42, held_out_fraction=0.3)


def test_display_name():
    assert display_name("electronics.smartphone", None, "123") == "Smartphone (electronics)"
    assert display_name("appliances.kitchen.coffee_grinder", None, "1") == "Coffee grinder (appliances)"
    assert display_name(None, "lg, bosch", "2053013555631882655") == "Unnamed category 882655 (brands: lg, bosch)"
    assert display_name(None, None, "123") == "Unnamed category 123"
