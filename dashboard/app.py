"""Small Streamlit front end over the dbt marts.

pip install -e ".[dashboard]"
streamlit run dashboard/app.py
"""

from __future__ import annotations

import os

import altair as alt
import duckdb
import streamlit as st

DB = os.environ.get("NZWEATHER_DUCKDB_PATH", "data/warehouse.duckdb")

VARIABLES = {
    "temp_c": "Temperature (°C)",
    "dewpoint_c": "Dew point (°C)",
    "wind_speed_kt": "Wind speed (kt)",
    "wind_dir_deg": "Wind direction (°)",
    "pressure_hpa": "Pressure (hPa)",
}


SECTORS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW", "calm/variable"]


@st.cache_data(ttl=600)
def query(sql: str, params: list | None = None):
    # read_only lets the dashboard run alongside Airflow; it fails only while
    # a load holds the write lock, which lasts seconds.
    with duckdb.connect(DB, read_only=True) as con:
        return con.execute(sql, params or []).df()


st.set_page_config(page_title="How good are NZ weather forecasts?", layout="wide")
st.title("How good are NZ weather forecasts?")
st.caption("Open-Meteo model forecasts verified against METAR observations at four NZ airports.")

skill = query("select * from marts.mart_forecast_skill")
if skill.empty:
    st.warning("No data yet. Run a backfill and `dbt build` first (see README).")
    st.stop()

c1, c2, c3 = st.columns(3)
variable = c1.selectbox("Variable", list(VARIABLES), format_func=VARIABLES.get)
cities = c2.multiselect("Cities", sorted(skill.city.unique()), default=sorted(skill.city.unique()))
source = c3.radio(
    "Forecast source",
    ["previous_runs", "live_snapshot"],
    format_func={"previous_runs": "Past runs (24h steps)", "live_snapshot": "Hourly snapshots"}.get,
    horizontal=True,
)

df = skill[(skill.variable == variable) & (skill.city.isin(cities)) & (skill.forecast_source == source)]
if df.empty:
    st.info("No pairs for this selection yet. Hourly snapshots accumulate while Airflow runs.")
    st.stop()

# Pair-weighted average across the selected cities.
df = df.assign(abs_sum=df.mae * df.n_pairs, err_sum=df.bias * df.n_pairs)
by_model = df.groupby(["model", "lead_hours"], as_index=False)[["abs_sum", "err_sum", "n_pairs"]].sum()
by_model["MAE"] = by_model.abs_sum / by_model.n_pairs
by_model["Bias"] = by_model.err_sum / by_model.n_pairs

left, right = st.columns(2)
for col, metric, help_text in (
    (left, "MAE", "Mean absolute error: lower is better."),
    (right, "Bias", "Forecast minus observed: above zero means the forecast runs high."),
):
    col.subheader(f"{metric} by lead time")
    col.caption(help_text)
    col.altair_chart(
        alt.Chart(by_model)
        .mark_line(point=True)
        .encode(
            x=alt.X("lead_hours:Q", title="Lead time (hours)"),
            y=alt.Y(f"{metric}:Q", title=VARIABLES[variable]),
            color=alt.Color("model:N", title="Model"),
            tooltip=["model", "lead_hours", alt.Tooltip(f"{metric}:Q", format=".2f"), "n_pairs"],
        ),
        width="stretch",
    )

st.subheader("By city at 24 hours ahead")
table = df[df.lead_hours == 24][["city", "model", "n_pairs", "bias", "mae", "rmse", "p90_abs_error"]]
st.dataframe(table.sort_values(["city", "mae"]), hide_index=True, width="stretch")

if variable == "wind_speed_kt":
    st.subheader("Wind speed error by observed wind direction (24h ahead)")
    sector = query(
        "select * from marts.mart_skill_by_wind_sector where lead_hours = 24 and city in (select unnest(?))",
        [cities],
    )
    st.altair_chart(
        alt.Chart(sector)
        .mark_bar()
        .encode(
            x=alt.X("observed_wind_sector:N", sort=SECTORS, title="Observed wind from"),
            y=alt.Y("mean(bias_kt):Q", title="Bias (kt)"),
            column=alt.Column("city:N"),
            tooltip=["city", "observed_wind_sector", "model", "n_pairs", "bias_kt", "mae_kt"],
        ),
    )
