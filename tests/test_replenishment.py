import pytest
from demandlens.inventory.replenishment import recommend


def test_recommend_basic():
    res = recommend(140, units_per_event=2, stock=50, incoming=30, lead_time_days=3, safety_stock=20)
    assert res["recommended_units"] == 90
    assert res["effective_incoming"] == 0.0


def test_recommend_incoming_in_time():
    res = recommend(
        140,
        units_per_event=2,
        stock=50,
        incoming=30,
        lead_time_days=3,
        safety_stock=20,
        incoming_arrives_in_time=True,
    )
    assert res["recommended_units"] == 60
    assert res["effective_incoming"] == 30.0


def test_recommend_lead_time_over_7():
    res = recommend(forecast_events=100, lead_time_days=8)
    assert res["recommended_units"] is None
    assert len(res["warnings"]) > 0


def test_recommend_negative_raises():
    with pytest.raises(ValueError):
        recommend(forecast_events=100, stock=-1, lead_time_days=3)
