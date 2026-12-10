"""Streamlit dashboard: reads MongoDB and shows the benchmark. Started by compose.yaml -> http://localhost:8501"""
import os

import altair as alt
import pandas as pd
import streamlit as st
from pymongo import MongoClient

BLUE, ORANGE, GRAY = "#257de0", "#f47230", "#b8b8b8"
st.set_page_config(page_title="Coffee roasters benchmark", layout="wide")


@st.cache_data(ttl=60)
def load():
    client = MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27018"), serverSelectionTimeoutMS=5000)
    df = pd.DataFrame(list(client["coffee"]["coffees"].find({}, {"_id": 0})))
    if df.empty:
        return df
    for col, default in (("role", "competitor"), ("kind", "roasted")):   # older runs had no such columns
        df[col] = df[col].fillna(default) if col in df else default
    # the same coffee in beans and ground has the same price: one row per coffee and per weight
    return df.drop_duplicates(subset=["roaster", "name", "weight_g"])


EAST_AFRICA = ["Ethiopia", "Kenya", "Rwanda", "Burundi", "Tanzania", "Uganda", "DR Congo", "Malawi", "Zambia"]

everything = load()
if everything.empty:
    df = everything
else:
    df = everything[(everything.role == "competitor") & (everything.kind == "roasted")]      # the market
st.title("☕ Specialty coffee roasters benchmark")
if df.empty:
    st.warning("No data yet: run the scraper (docker compose up -d --build).")
    st.stop()

# ----- filters, on one row -----
c1, c2, c3 = st.columns(3)
roasters = c1.multiselect("Roaster", sorted(df.roaster.unique()), default=sorted(df.roaster.unique()))
weights = c2.multiselect("Weight (g)", sorted(df.weight_g.unique()), default=[w for w in (250, 1000) if w in df.weight_g.values])
no_decaf = c3.checkbox("Without decaf", value=True)
d = df[df.roaster.isin(roasters)]
if weights:
    d = d[d.weight_g.isin(weights)]
if no_decaf:
    d = d[~d.decaf]

# ----- key figures -----
k1, k2, k3, k4 = st.columns(4)
k1.metric("Coffees", len(d))
k2.metric("Roasters", d.roaster.nunique())
k3.metric("Median price per kg", f"{d.price_per_kg.median():.0f} €")
mada = d[d.origin == "Madagascar"]
k4.metric("Coffees from Madagascar", len(mada))

# ----- 1. price per kg by roaster -----
st.subheader("Price per kg by roaster (€/kg)")
st.altair_chart(alt.Chart(d).mark_boxplot(color=BLUE, size=28).encode(
    x=alt.X("price_per_kg:Q", title="€ / kg"),
    y=alt.Y("roaster:N", title=None, sort=alt.EncodingSortField("price_per_kg", op="median", order="descending")),
    tooltip=["roaster", "name", "price_per_kg"]), width="stretch")

# ----- 2. median price by origin -----
st.subheader("Median price per kg by origin (at least 3 coffees, + Madagascar in orange)")
by_origin = (d.dropna(subset=["origin"]).groupby("origin")
             .agg(price_kg=("price_per_kg", "median"), coffees=("name", "count")).reset_index())
by_origin = by_origin[(by_origin.coffees >= 3) | (by_origin.origin == "Madagascar")]
st.altair_chart(alt.Chart(by_origin).mark_bar(cornerRadiusEnd=4).encode(
    x=alt.X("price_kg:Q", title="€ / kg (median)"),
    y=alt.Y("origin:N", title=None, sort="-x"),
    color=alt.condition(alt.datum.origin == "Madagascar", alt.value(ORANGE), alt.value(BLUE)),
    tooltip=["origin", alt.Tooltip("price_kg:Q", format=".1f"), "coffees"]), width="stretch")

# ----- 3. process -----
st.subheader("Median price per kg by process")
by_process = (d.dropna(subset=["process"]).groupby("process")
              .agg(price_kg=("price_per_kg", "median"), coffees=("name", "count")).reset_index())
st.altair_chart(alt.Chart(by_process).mark_bar(color=BLUE, cornerRadiusEnd=4).encode(
    x=alt.X("price_kg:Q", title="€ / kg (median)"), y=alt.Y("process:N", title=None, sort="-x"),
    tooltip=["process", alt.Tooltip("price_kg:Q", format=".1f"), "coffees"]), width="stretch")

# ----- 4. Madagascar -----
st.subheader("Focus on Madagascar: is it on the market?")
if mada.empty:
    st.info("No coffee from Madagascar at the scraped roasters: this origin is absent from the market studied.")
else:
    st.dataframe(mada[["roaster", "name", "weight_g", "price", "price_per_kg", "process", "notes", "url"]])

st.subheader("All the data")
st.dataframe(d[["roaster", "name", "variant", "weight_g", "price", "price_per_kg", "origin", "process",
                "notes", "available", "method", "url"]], width="stretch")
