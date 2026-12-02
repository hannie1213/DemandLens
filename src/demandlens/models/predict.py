import json
from datetime import timedelta
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ..features.build_features import build_features
from ..features.events import EVENT_FEATURES, add_event_features
from .baselines import last_week, weekly_average

REQUIRED_COLUMNS = ("date", "category_id", "views", "cart", "purchase")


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

    def _warnings(self, cid, row):
        notes = []
        if self.card.get("use_category") and cid not in self.card["training_categories"]:
            notes.append("category_not_in_training_set")
        low, high = self.card["training_range"]["purchase_last7_total"]
        value = float(row["purchase_last7_total"])
        if value < low or value > high:
            notes.append("last_week_purchases_outside_training_range")
        if value == 0:
            notes.append("no_purchases_in_last_week")
        return notes

    def predict(self, history_df):
        df = self._prepare(history_df)
        result = {}
        for cid, group in df.groupby("category_id", sort=True):
            window, daily = self._window(group)
            config = {
                "daily_rows": daily,
                "category_ids": self.card["training_categories"],
                "holidays": self.card.get("holidays", []),
            }
            row = build_features([window], config, self.card["use_behavior"], self.card["use_category"])[0]
            if any(c in EVENT_FEATURES for c in self.feature_cols):
                row = add_event_features([row], self.card.get("events", {}))[0]
            x = pd.DataFrame([{c: float(row[c]) for c in self.feature_cols}], columns=self.feature_cols)
            forecast = float(np.clip(self.model.predict(x)[0], 0, None))
            result[cid] = {
                "forecast": forecast,
                "baseline_last_week": float(last_week([window], daily)[0]),
                "baseline_weekly_average": float(weekly_average([window], daily)[0]),
                "target_start_date": window["target_start_date"],
                "target_end_date": window["target_end_date"],
                "warnings": self._warnings(cid, row),
            }
        return result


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
