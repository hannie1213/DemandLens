import json
from pathlib import Path
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from demandlens.inventory.replenishment import recommend
from demandlens.models.predict import load_model

st.set_page_config(page_title="DemandLens", layout="wide")


@st.cache_resource
def get_predictor():
    m_path = Path("models/final_model.joblib")
    c_path = Path("models/model_card.json")
    if m_path.exists() and c_path.exists():
        try:
            return load_model(m_path, c_path), None
        except Exception as e:
            return None, str(e)
    return None, "Model files not found in models/."


def load_json(p):
    path = Path(p)
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def load_category_labels():
    p = Path("data/processed/category_names.csv")
    labels = {}
    if p.exists():
        try:
            df = pd.read_csv(p)
            if "category_id" in df.columns and "category_code" in df.columns:
                for cid, code in zip(df["category_id"].astype(str), df["category_code"]):
                    code_str = "" if pd.isna(code) else str(code).strip()
                    labels[cid] = f"{code_str} ({cid})" if code_str else cid
        except Exception:
            pass
    return labels


def load_daily():
    for cand in [
        "data/processed/daily_category.csv",
        "data/processed/daily_product_home_2019Oct-2020Feb.csv",
        "data/processed/daily_all_categories.csv",
    ]:
        p = Path(cand)
        if p.exists():
            try:
                df = pd.read_csv(p)
                if "date" in df.columns:
                    df["date"] = pd.to_datetime(df["date"], errors="coerce")
                    df = df.dropna(subset=["date"])
                if "category_id" in df.columns:
                    df["category_id"] = df["category_id"].astype(str)
                for col in ("views", "cart", "purchase"):
                    if col in df.columns:
                        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)
                return df
            except Exception:
                pass
    return None


def validate_df(df, lookback):
    errs = []
    if df is None or df.empty:
        return False, ["Input data is empty."]
    for col in ("date", "views", "cart", "purchase"):
        if col not in df.columns:
            errs.append(f"Missing column: {col}")
    if errs:
        return False, errs

    work = df.copy()
    work["date"] = pd.to_datetime(work["date"], errors="coerce")
    if work["date"].isna().any():
        return False, ["Invalid date value found."]
    if work["date"].duplicated().any():
        return False, ["Duplicate dates found."]

    work = work.sort_values("date")
    if len(work) < lookback:
        return False, [f"Need at least {lookback} days of data, got {len(work)}."]

    tail = work.tail(lookback)
    span = (tail["date"].iloc[-1] - tail["date"].iloc[0]).days + 1
    if span != lookback:
        return False, [f"Dates in the {lookback}-day window must be continuous."]

    for col in ("views", "cart", "purchase"):
        vals = pd.to_numeric(tail[col], errors="coerce")
        if vals.isna().any():
            return False, [f"Non-numeric value in {col}."]
        if (vals < 0).any():
            return False, [f"Negative value in {col}."]
    return True, []


def footer():
    st.markdown("---")
    st.caption(
        "Data source: 2019-2020 public e-commerce logs (not Southeast Asia seller data). "
        "Target is 7-day purchase events, not orders or unit sales. "
        "Replenishment is a rule-based scenario estimate from seller assumptions, not live stock validation."
    )


predictor, pred_err = get_predictor()
card = predictor.card if predictor is not None else load_json("models/model_card.json")
metrics = load_json("models/metrics.json")
daily_df = load_daily()
cat_labels = load_category_labels()

lookback = int(card.get("lookback_days", 14))
train_cats = [str(x) for x in card.get("training_categories", [])]
held_cats = [str(x) for x in card.get("held_out_categories", [])]

st.sidebar.title("DemandLens")
nav = st.sidebar.radio(
    "Navigation",
    ["Home", "Weekly Demand Forecast", "Historical Replay", "Model Insights"],
)


def fmt_cat(cid):
    return cat_labels.get(str(cid), str(cid))


if nav == "Home":
    st.title("DemandLens")
    st.write("Weekly purchase event reference and rule-based replenishment helper for e-commerce categories.")
    st.write("1. Go to **Weekly Demand Forecast** for demo, manual input, or CSV upload.")
    st.write("2. Go to **Historical Replay** to compare past predictions against actual 7-day totals.")
    st.write("3. Go to **Model Insights** to view test metrics, ablations, and charts.")
    if pred_err:
        st.warning(f"Predictor status: {pred_err}")
    else:
        st.success(f"Loaded model: {card.get('model')} ({card.get('variant', '')}), lookback={lookback}d, horizon={card.get('horizon_days', 7)}d.")

elif nav == "Weekly Demand Forecast":
    st.title("Weekly Demand Forecast")
    if predictor is None:
        st.error(f"Cannot run prediction: {pred_err}")
    else:
        cat_list = train_cats[:50] if train_cats else ["2053013552226107603"]
        cid = st.selectbox("Category", cat_list, format_func=fmt_cat)
        if cid in train_cats:
            st.caption("Category is in training_categories.")
        elif cid in held_cats:
            st.warning("Category is in held_out_categories.")
        else:
            st.info("Category is outside training_categories.")

        mode = st.radio("Input Mode", ["Demo", "Manual Input", "Upload CSV"], horizontal=True)
        df_in = None

        if mode == "Demo":
            if daily_df is not None and "category_id" in daily_df.columns:
                sub = daily_df[daily_df["category_id"] == cid].sort_values("date")
                if len(sub) >= lookback:
                    idx = st.slider("End date index", lookback - 1, len(sub) - 1, len(sub) - 1)
                    df_in = sub.iloc[idx - lookback + 1 : idx + 1][["date", "views", "cart", "purchase"]].copy()
            if df_in is None:
                df_in = pd.DataFrame({
                    "date": pd.date_range("2020-02-01", periods=lookback, freq="D"),
                    "views": [120] * lookback,
                    "cart": [15] * lookback,
                    "purchase": [4] * lookback,
                })

        elif mode == "Manual Input":
            if st.button("Load Example"):
                st.session_state["m7_manual"] = pd.DataFrame({
                    "date": pd.date_range("2020-02-01", periods=lookback, freq="D").strftime("%Y-%m-%d"),
                    "views": [100 + i * 4 for i in range(lookback)],
                    "cart": [10 + i for i in range(lookback)],
                    "purchase": [3 + (i % 4) for i in range(lookback)],
                })
            base_df = st.session_state.get(
                "m7_manual",
                pd.DataFrame({
                    "date": pd.date_range("2020-02-01", periods=lookback, freq="D").strftime("%Y-%m-%d"),
                    "views": [0] * lookback,
                    "cart": [0] * lookback,
                    "purchase": [0] * lookback,
                }),
            )
            df_in = st.data_editor(base_df, num_rows="dynamic", use_container_width=True)

        else:
            st.download_button(
                "Download CSV Template",
                data="date,category_id,views,cart,purchase\n2020-02-01,1001,100,10,3\n",
                file_name="template.csv",
                mime="text/csv",
            )
            up = st.file_uploader("Upload CSV", type=["csv"])
            if up is not None:
                try:
                    raw = pd.read_csv(up)
                    if "category_id" in raw.columns:
                        raw["category_id"] = raw["category_id"].astype(str)
                        raw = raw[raw["category_id"] == str(cid)]
                    df_in = raw
                except Exception as e:
                    st.error(f"CSV read error: {e}")

        ok, errs = validate_df(df_in, lookback)
        if not ok:
            for e in errs:
                st.error(e)
        else:
            clean = df_in.copy()
            clean["date"] = pd.to_datetime(clean["date"])
            clean = clean.sort_values("date").tail(lookback).copy()
            clean["category_id"] = str(cid)

            try:
                res_map = predictor.predict(clean[["date", "category_id", "views", "cart", "purchase"]])
                info = res_map[str(cid)]
            except Exception as e:
                st.error(f"Prediction failed: {e}")
                info = None

            if info is not None:
                for w in info.get("warnings", []):
                    st.warning(f"Warning: {w}")

                fc = float(info["forecast"])
                b_last = float(info["baseline_last_week"])
                b_avg = info.get("baseline_weekly_average")

                c1, c2, c3 = st.columns(3)
                c1.metric("Next 7d Forecast (Events)", f"{fc:.1f}")
                c2.metric("Last 7d Baseline A", f"{b_last:.1f}")
                if b_last > 0:
                    pct = (fc - b_last) / b_last * 100
                    c3.metric("Change vs Last 7d", f"{pct:+.1f}%")
                else:
                    c3.metric("Change vs Last 7d", "N/A")

                if b_avg is not None:
                    st.caption(f"Historical weekly average baseline: {float(b_avg):.1f}")

                if b_last > 0:
                    if fc >= b_last * 1.15:
                        st.info("Demand note: higher than last week; consider checking inventory early.")
                    elif fc <= b_last * 0.85:
                        st.info("Demand note: lower than last week; be cautious about adding stock.")
                    else:
                        st.info("Demand note: close to last week's level.")

                fig = go.Figure()
                fig.add_trace(go.Scatter(x=clean["date"], y=clean["purchase"], mode="lines+markers", name="Purchase"))
                fig.add_trace(go.Scatter(x=clean["date"], y=clean["views"], mode="lines", name="Views", yaxis="y2"))
                fig.update_layout(
                    xaxis_title="Date",
                    yaxis=dict(title="Purchase"),
                    yaxis2=dict(title="Views", overlaying="y", side="right"),
                    height=300,
                )
                st.plotly_chart(fig, use_container_width=True)

                dl_csv = pd.DataFrame({
                    "category_id": [cid],
                    "forecast_7d": [fc],
                    "baseline_last_week": [b_last],
                    "baseline_weekly_average": [b_avg],
                }).to_csv(index=False)
                st.download_button("Download Output CSV", data=dl_csv, file_name="forecast_output.csv", mime="text/csv")

                with st.expander("Replenishment Reference"):
                    st.caption("Rule-based estimate from seller assumptions; not a model output.")
                    stock = st.number_input("Current stock", min_value=0.0, value=10.0, step=1.0)
                    incoming = st.number_input("Incoming stock", min_value=0.0, value=0.0, step=1.0)
                    in_time = st.checkbox("Incoming stock arrives before needed", value=False)
                    lead = st.number_input("Lead time (days)", min_value=1, max_value=30, value=3, step=1)
                    upe = st.number_input("Units per purchase event", min_value=0.0, value=1.0, step=0.5)
                    safety = st.number_input("Safety stock", min_value=0.0, value=0.0, step=1.0)

                    rep = recommend(fc, units_per_event=upe, stock=stock, incoming=incoming, lead_time_days=int(lead), safety_stock=safety, incoming_arrives_in_time=in_time)
                    for w in rep["warnings"]:
                        st.warning(w)
                    if rep["recommended_units"] is not None:
                        st.success(f"Estimated replenishment reference: {rep['recommended_units']} units (7d est. units: {rep['forecast_units_7d']})")
                    for a in rep["assumptions"]:
                        st.caption(f"* {a}")

elif nav == "Historical Replay":
    st.title("Historical Replay")
    if predictor is None or daily_df is None:
        st.warning("Predictor or daily dataset is not available.")
    else:
        cats = sorted(daily_df["category_id"].unique().tolist())
        cid = st.selectbox("Category", cats, format_func=fmt_cat)
        sub = daily_df[daily_df["category_id"] == cid].sort_values("date").reset_index(drop=True)
        if len(sub) < lookback + 7:
            st.warning("Not enough rows for historical replay.")
        else:
            end_i = st.slider("Cut-off index", lookback - 1, len(sub) - 8, len(sub) - 8)
            hist_slice = sub.iloc[end_i - lookback + 1 : end_i + 1][["date", "category_id", "views", "cart", "purchase"]].copy()
            actual_7d = float(sub.iloc[end_i + 1 : end_i + 8]["purchase"].sum())
            out = predictor.predict(hist_slice)[str(cid)]
            f_val = float(out["forecast"])
            b_val = float(out["baseline_last_week"])

            st.write(f"History: {hist_slice['date'].min().strftime('%Y-%m-%d')} to {hist_slice['date'].max().strftime('%Y-%m-%d')}")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Forecast (7d)", f"{f_val:.1f}")
            c2.metric("Actual Next 7d", f"{actual_7d:.1f}")
            c3.metric("Baseline Last 7d", f"{b_val:.1f}")
            c4.metric("Abs Error", f"{abs(f_val - actual_7d):.1f}")

            fig = go.Figure(go.Bar(x=["Actual Next 7d", "Forecast", "Baseline Last 7d"], y=[actual_7d, f_val, b_val]))
            fig.update_layout(yaxis_title="Purchase Events", height=300)
            st.plotly_chart(fig, use_container_width=True)

elif nav == "Model Insights":
    st.title("Model Insights")
    if metrics:
        comp = metrics.get("model_comparison", {}).get("all", {})
        if comp:
            st.subheader("Test Split Comparison (All Categories)")
            st.dataframe(pd.DataFrame(comp).T, use_container_width=True)
        abl = metrics.get("ablation", {})
        if abl:
            st.subheader("Ablation Summary")
            st.json(abl)
    else:
        st.info("models/metrics.json not found.")

    img_candidates = [
        "reports/figures/e1_model_comparison.png",
        "reports/figures/e5_category_errors.png",
        "reports/figures/feature_importance.png",
        "reports/figures/weekly_regime.png",
        "reports/figures/eda_category_concentration.png",
        "reports/figures/eda_funnel.png",
        "reports/figures/eda_trend.png",
        "reports/figures/eda_weekday.png",
        "reports/figures/eda_zero_purchase.png",
    ]
    shown = [p for p in img_candidates if Path(p).exists()]
    if shown:
        st.subheader("Saved Figures")
        for p in shown:
            st.image(p, caption=p, use_container_width=True)

footer()
