from datetime import date, timedelta

from demandlens.features.events import add_event_features, detect_site_events, drop_days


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
