from datetime import timedelta

import numpy as np

from ..data.quality import parse_day

BASELINES = ("last_week", "weekly_average")


def _purchase_lookup(daily_rows):
    return {(str(r["category_id"]), r["date"]): float(r["purchase"]) for r in daily_rows}


def _window_total(lookup, category_id, start, end):
    total = 0.0
    day = start
    while day <= end:
        key = (category_id, day.isoformat())
        if key not in lookup:
            raise ValueError(f"No daily purchase for {key}")
        total += lookup[key]
        day += timedelta(days=1)
    return total


def _weeks_in_window(window):
    start = parse_day(window["input_start_date"])
    end = parse_day(window["input_end_date"])
    return ((end - start).days + 1) // 7


def last_week(windows, daily_rows):
    lookup = _purchase_lookup(daily_rows)
    out = []
    for w in windows:
        if _weeks_in_window(w) < 1:
            raise ValueError("Input window shorter than 7 days")
        end = parse_day(w["input_end_date"])
        out.append(_window_total(lookup, str(w["category_id"]), end - timedelta(days=6), end))
    return np.asarray(out, dtype=float)


def weekly_average(windows, daily_rows):
    lookup = _purchase_lookup(daily_rows)
    out = []
    for w in windows:
        weeks = _weeks_in_window(w)
        if weeks < 1:
            raise ValueError("Input window shorter than 7 days")
        end = parse_day(w["input_end_date"])
        start = end - timedelta(days=7 * weeks - 1)
        out.append(_window_total(lookup, str(w["category_id"]), start, end) / weeks)
    return np.asarray(out, dtype=float)


def all_baselines(windows, daily_rows):
    return {
        "last_week": last_week(windows, daily_rows),
        "weekly_average": weekly_average(windows, daily_rows),
    }
