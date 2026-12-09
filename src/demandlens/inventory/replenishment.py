import math


def recommend(
    forecast_events,
    units_per_event=1.0,
    stock=0.0,
    incoming=0.0,
    lead_time_days=3,
    safety_stock=0.0,
    incoming_arrives_in_time=False,
):
    warnings = []
    assumptions = [
        "Forecast is 7-day purchase events, not order count or exact unit sales.",
        "Units per purchase event and safety stock come from user assumptions.",
        "Weekly demand is assumed spread evenly across the 7-day forecast window.",
        "Incoming stock is deducted only when arrival before need is confirmed.",
        "Rule-based reference only; not validated on real store stock.",
    ]

    for name, val in [
        ("forecast_events", forecast_events),
        ("units_per_event", units_per_event),
        ("stock", stock),
        ("incoming", incoming),
        ("safety_stock", safety_stock),
    ]:
        if val is None or float(val) < 0:
            raise ValueError(f"{name} must be >= 0")

    if isinstance(lead_time_days, bool) or int(lead_time_days) != lead_time_days or int(lead_time_days) < 1:
        raise ValueError("lead_time_days must be an integer >= 1")

    lead_time_days = int(lead_time_days)
    forecast_units = float(forecast_events) * float(units_per_event)

    if lead_time_days > 7:
        warnings.append("Lead time > 7 days: no numeric order suggestion beyond the 7-day horizon.")
        return {
            "forecast_units_7d": round(forecast_units, 2),
            "lead_time_demand": None,
            "effective_incoming": 0.0,
            "recommended_units": None,
            "warnings": warnings,
            "assumptions": assumptions,
        }

    lead_time_demand = forecast_units * (lead_time_days / 7.0)
    used_incoming = float(incoming) if incoming_arrives_in_time else 0.0
    if float(incoming) > 0 and not incoming_arrives_in_time:
        warnings.append("Incoming stock not deducted because timely arrival is not confirmed.")

    need = lead_time_demand + float(safety_stock) - float(stock) - used_incoming
    recommended_units = max(0, math.ceil(need))

    return {
        "forecast_units_7d": round(forecast_units, 2),
        "lead_time_demand": round(lead_time_demand, 2),
        "effective_incoming": round(used_incoming, 2),
        "recommended_units": int(recommended_units),
        "warnings": warnings,
        "assumptions": assumptions,
    }
