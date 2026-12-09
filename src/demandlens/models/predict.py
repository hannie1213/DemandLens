import json
from datetime import timedelta
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ..data.quality import parse_day
from ..features.build_features import build_features
from ..features.events import EVENT_FEATURES, add_event_features, detect_site_events
from .baselines import last_week

REQUIRED_COLUMNS = ("date", "category_id", "views", "cart", "purchase")
REFERENCE_DAYS = 28
MIN_REFERENCE_WEEKS = 2


class Predictor:
    def __init__(self, model, card):
        self.model = model
        self.card = card
        self.lookback = int(card["lookback_days"])
        self.horizon = int(card["horizon_days"])
        self.feature_cols = list(card["features"])

    def _prepare(self, history_df):
        df = pd.DataFrame(history_df).copy()
        missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            raise ValueError(f"Missing columns: {', '.join(missing)}")
        if df.empty:
            raise ValueError("History is empty")
        df["category_id"] = df["category_id"].astype(str)
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        if df["date"].isna().any():
            raise ValueError("Invalid date values")
        for col in ("views", "cart", "purchase"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
            if df[col].isna().any():
                raise ValueError(f"Column {col} has missing or non-numeric values")
            if (df[col] < 0).any():
                raise ValueError(f"Column {col} has negative values")
        if df.duplicated(["category_id", "date"]).any():
            raise ValueError("Duplicate category/date rows")
        return df

    def _window(self, group):
        group = group.sort_values("date")
        if len(group) < self.lookback:
            raise ValueError(
                f"Category {group['category_id'].iloc[0]}: {len(group)} days given, {self.lookback} required"
            )
        group = group.tail(self.lookback)
        span = (group["date"].iloc[-1] - group["date"].iloc[0]).days + 1
        if span != self.lookback:
            raise ValueError(f"Category {group['category_id'].iloc[0]}: dates are not continuous")
        origin = group["date"].iloc[-1].date()
        daily = [
            {
                "date": d.date().isoformat(),
                "category_id": cid,
                "category_code": "",
                "views": int(v),
                "cart": int(c),
                "purchase": int(p),
            }
            for d, cid, v, c, p in group[["date", "category_id", "views", "cart", "purchase"]].itertuples(index=False)
        ]
        window = {
            "sample_id": 0,
            "category_id": daily[0]["category_id"],
            "input_start_date": daily[0]["date"],
            "input_end_date": origin.isoformat(),
            "target_start_date": (origin + timedelta(days=1)).isoformat(),
            "target_end_date": (origin + timedelta(days=self.horizon)).isoformat(),
        }
        return window, daily

    def _uses_events(self):
        return any(c in EVENT_FEATURES for c in self.feature_cols)

    def _uses_calendar(self):
        return "ev_target_promo_days" in self.feature_cols

    def _week_weight(self, row, fallback):
        rule = self.card.get("promo_weeks")
        if not rule:
            return None, None
        k = int(rule["min_days"])
        if row.get("ev_target_promo_days", 0) >= k or row.get("ev_input_promo_days_last7", 0) >= k:
            return "promo", float(rule["shrink_weight"])
        return "normal", 0.0 if fallback else float(self.card["shrink_weight"])

    def _blend(self, x, weight):
        inner = getattr(self.model, "regressor_", self.model)
        base = float(x[getattr(self.model, "scale_column", "purchase_last7_total")].iloc[0])
        raw = float(np.clip(inner.predict(x)[0], 0, None))
        return max(base + weight * (raw - base), 0.0)

    def _promo_days(self, df, promo_days):
        if promo_days is not None:
            days = {pd.Timestamp(d).date().isoformat() for d in promo_days}
            return days, set()
        known = set(self.card.get("events", {}).get("promo_days", []))
        period = self.card.get("training_period", {})
        low, high = period.get("input_start"), period.get("target_end")
        rows = [
            {"date": d.date().isoformat(), "views": v, "cart": c, "purchase": p}
            for d, v, c, p in df[["date", "views", "cart", "purchase"]].itertuples(index=False)
        ]
        table = detect_site_events(rows)["table"]
        promo, unknown = set(), set()
        for day, flagged, has_ref in table[["promo", "has_reference"]].itertuples():
            if low and high and low <= day <= high:
                if day in known:
                    promo.add(day)
            elif has_ref:
                if flagged:
                    promo.add(day)
            else:
                unknown.add(day)
        return promo, unknown

    @staticmethod
    def _weekly_average(group):
        group = group.sort_values("date")
        dates = group["date"].to_list()
        n = 1
        while n < min(len(dates), REFERENCE_DAYS) and (dates[-n] - dates[-n - 1]).days == 1:
            n += 1
        weeks = n // 7
        if weeks < MIN_REFERENCE_WEEKS:
            return None
        return float(group["purchase"].tail(7 * weeks).sum()) / weeks

    def _warnings(self, cid, row, window=None, unknown_promo=()):
        notes = []
        if self.card.get("use_category") and cid not in self.card["training_categories"]:
            notes.append("category_not_in_training_set")
        low, high = self.card["training_range"]["purchase_last7_total"]
        value = float(row["purchase_last7_total"])
        if value < low or value > high:
            notes.append("last_week_purchases_outside_training_range")
        if value == 0:
            notes.append("no_purchases_in_last_week")
        if window is not None and unknown_promo and self._uses_events():
            start = parse_day(window["input_start_date"])
            end = parse_day(window["input_end_date"])
            days = {(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)}
            if days & set(unknown_promo):
                notes.append("promo_days_unknown")
        return notes

    def predict(self, history_df, promo_days=None, fallback=False):
        df = self._prepare(history_df)
        promo, unknown = (set(), set())
        if self._uses_events():
            promo, unknown = self._promo_days(df, promo_days)
        result = {}
        for cid, group in df.groupby("category_id", sort=True):
            window, daily = self._window(group)
            config = {
                "daily_rows": daily,
                "category_ids": self.card["training_categories"],
                "holidays": self.card.get("holidays", []),
            }
            row = build_features([window], config, self.card["use_behavior"], self.card["use_category"])[0]
            if self._uses_events():
                row = add_event_features([row], {"promo_days": sorted(promo)})[0]
            x = pd.DataFrame([{c: float(row[c]) for c in self.feature_cols}], columns=self.feature_cols)
            week_type, weight = self._week_weight(row, fallback)
            if weight is None:
                forecast = float(np.clip(self.model.predict(x)[0], 0, None))
            else:
                forecast = self._blend(x, weight)
            result[cid] = {
                "forecast": forecast,
                "baseline_last_week": float(last_week([window], daily)[0]),
                "baseline_weekly_average": self._weekly_average(group),
                "target_start_date": window["target_start_date"],
                "target_end_date": window["target_end_date"],
                "warnings": self._warnings(cid, row, window, unknown),
            }
            if weight is not None:
                result[cid]["week_type"] = week_type
                result[cid]["shrink_weight"] = weight
                normal = float(self.card["shrink_weight"]) if week_type == "normal" else weight
                result[cid]["model_forecast"] = self._blend(x, normal)
            if self._uses_calendar() and promo_days is None:
                result[cid]["warnings"].append("promo_calendar_missing")
        return result


def check_fallback(records, card):
    rule = card.get("fallback") or {}
    n = int(rule.get("weeks", 4))
    threshold = float(rule.get("threshold", 1.1))
    df = pd.DataFrame(records)
    if df.empty:
        return {"weeks": [], "ratio": None, "fallback": False}
    if "week_type" in df.columns:
        df = df[df["week_type"] == "normal"]
    forecast = "model_forecast" if "model_forecast" in df.columns else "forecast"
    weeks = sorted(df["target_start_date"].astype(str).unique())[-n:]
    q = df[df["target_start_date"].astype(str).isin(weeks)]
    model_err = float((q["actual"] - q[forecast]).abs().sum())
    base_err = float((q["actual"] - q["baseline_last_week"]).abs().sum())
    ratio = model_err / base_err if base_err else (float("inf") if model_err else 1.0)
    return {"weeks": weeks, "ratio": ratio, "fallback": len(weeks) == n and ratio > threshold}


def save_model(model, card, model_path, card_path=None):
    model_path = Path(model_path)
    card_path = Path(card_path) if card_path else model_path.with_name("model_card.json")
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, model_path, compress=3)
    card_path.write_text(json.dumps(card, indent=2, ensure_ascii=False), encoding="utf-8")
    return model_path, card_path


def load_model(path, card_path=None):
    path = Path(path)
    card_path = Path(card_path) if card_path else path.with_name("model_card.json")
    card = json.loads(card_path.read_text(encoding="utf-8"))
    return Predictor(joblib.load(path), card)
