from datetime import date, timedelta

from demandlens.features.events import add_event_features, detect_site_events, drop_days, impute_outage_purchases


def _rows():
    start = date(2019, 10, 1)
    out = []
    for i in range(40):
        d = (start + timedelta(days=i)).isoformat()
        views, purchase = 1000, 100
        if i == 20:
            views, purchase = 3000, 300
        if i == 30:
            purchase = 0
        out.append({"date": d, "category_id": "1", "category_code": "", "views": views, "cart": 10, "purchase": purchase})
    return out


def test_detect_promo_and_outage():
    ev = detect_site_events(_rows())
    assert ev["promo_days"] == ["2019-10-21"]
    assert ev["outage_days"] == ["2019-10-31"]


def test_drop_days():
    assert len(drop_days(_rows(), ["2019-10-31"])) == 39


def test_event_features_count_windows():
    row = {"input_start_date": "2019-10-08", "input_end_date": "2019-10-21", "target_start_date": "2019-10-22", "target_end_date": "2019-10-28"}
    out = add_event_features([row], {"promo_days": ["2019-10-21", "2019-10-10", "2019-10-25"], "season_days": ["2019-10-22"]})[0]
    assert out["ev_input_promo_days_last7"] == 1
    assert out["ev_input_promo_days_prev7"] == 1
    assert out["ev_target_promo_days"] == 1
    assert out["ev_target_season_days"] == 1


def test_detection_never_reads_later_days():
    rows = _rows()
    base = detect_site_events(rows)["table"]
    for cut in (15, 20, 25, 31):
        day = rows[cut]["date"]
        changed = [dict(r, views=r["views"] * 50, purchase=r["purchase"] * 50) if r["date"] > day else r for r in rows]
        other = detect_site_events(changed)["table"]
        assert other.loc[:day].equals(base.loc[:day])


def test_detection_needs_history_before_flagging():
    table = detect_site_events(_rows())["table"]
    assert not table["has_reference"].iloc[:5].any()
    assert table["has_reference"].iloc[5:].all()
    assert not table["promo"].iloc[:5].any()


def test_outage_imputation_uses_only_earlier_days():
    rows = _rows()
    later = [dict(r, purchase=r["purchase"] * 9) if r["date"] > "2019-10-31" else r for r in rows]
    a = {r["date"]: r["purchase"] for r in impute_outage_purchases(rows, ["2019-10-31"])}
    b = {r["date"]: r["purchase"] for r in impute_outage_purchases(later, ["2019-10-31"])}
    assert a["2019-10-31"] == b["2019-10-31"] == "100"
