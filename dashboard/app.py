"""Streamlit dashboard: reads MongoDB and shows the benchmark. Started by compose.yaml -> http://localhost:8501"""
import os

import altair as alt
import pandas as pd
import streamlit as st
from pymongo import MongoClient

BLUE, ORANGE, GRAY = "#257de0", "#f47230", "#b8b8b8"
YELLOW, RED, LAND = "#f2a600", "#ec4647", "#ececec"      # map: rare, absent, countries that grow no coffee
RARE_MAX = 4                                             # 1 to 4 coffees = "rare" on the market

# The coffee-growing countries the code can recognise (the same list as ORIGINS in cleaning.py),
# with their ISO 3166 numeric code: it is the "id" of each country in the world map.
COFFEE_COUNTRIES = {
    "Ethiopia": 231, "Kenya": 404, "Colombia": 170, "Brazil": 76, "Peru": 604, "Guatemala": 320, "Honduras": 340,
    "Costa Rica": 188, "El Salvador": 222, "Nicaragua": 558, "Panama": 591, "Mexico": 484, "Bolivia": 68,
    "Ecuador": 218, "Rwanda": 646, "Burundi": 108, "Tanzania": 834, "Uganda": 800, "DR Congo": 180,
    "Madagascar": 450, "Yemen": 887, "India": 356, "Indonesia": 360, "Papua New Guinea": 598, "Vietnam": 704,
    "China": 156, "Laos": 418, "Thailand": 764, "Philippines": 608, "Myanmar": 104, "Jamaica": 388, "Haiti": 332,
    "Cuba": 192, "Dominican Republic": 214, "Malawi": 454, "Zambia": 894, "Cameroon": 120, "Timor": 626,
    "Venezuela": 862,
}
# A short explanation of each process (how the coffee cherry becomes a green bean).
PROCESS_INFO = {
    "Washed": "the fruit is removed, the beans ferment in water and are washed before drying. "
              "A clean, bright cup that shows the acidity of the origin.",
    "Natural": "the whole cherry dries in the sun with the fruit still on it. "
               "A sweeter, fruitier cup, sometimes with wine-like notes.",
    "Honey": "the skin is removed but part of the sticky pulp (the \"honey\") stays on during drying. "
             "Between washed and natural: sweet and round.",
    "Anaerobic": "the cherries ferment in closed tanks without oxygen. "
                 "Intense, unusual aromas; an experimental process, often more expensive.",
    "Carbonic maceration": "a technique from winemaking: whole cherries ferment in tanks filled with CO2. "
                           "Very aromatic, rare and expensive.",
}
WORLD_MAP = "https://cdn.jsdelivr.net/npm/vega-datasets@2/data/world-110m.json"   # loaded by the browser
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


def representation(d):
    """One row per coffee-growing country: how many coffees and roasters use it (blends count for each country)."""
    per_country = (d.assign(country=d["countries"].fillna("").str.split(", ")).explode("country")
                   .query("country != ''"))
    stats = per_country.groupby("country").agg(coffees=("name", "count"), roasters=("roaster", "nunique"))
    table = pd.DataFrame({"country": list(COFFEE_COUNTRIES), "id": list(COFFEE_COUNTRIES.values())})
    table = table.join(stats, on="country").fillna({"coffees": 0, "roasters": 0})
    table[["coffees", "roasters"]] = table[["coffees", "roasters"]].astype(int)
    table["level"] = pd.cut(table.coffees, [-1, 0, RARE_MAX, 10**6],
                            labels=["Absent", f"Rare (1 to {RARE_MAX} coffees)", "Well represented"]).astype(str)
    return table.sort_values(["coffees", "country"])


EAST_AFRICA =["Ethiopia", "Kenya", "Rwanda", "Burundi", "Tanzania", "Uganda", "DR Congo", "Malawi", "Zambia"]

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
rep = representation(d)
k4.metric("Coffee countries absent", f"{(rep.coffees == 0).sum()} / {len(rep)}")

# ----- 1. price per kg by roaster -----
st.subheader("Price per kg by roaster (€/kg)")
st.altair_chart(alt.Chart(d).mark_boxplot(color=BLUE, size=28).encode(
    x=alt.X("price_per_kg:Q", title="€ / kg"),
    y=alt.Y("roaster:N", title=None, sort=alt.EncodingSortField("price_per_kg", op="median", order="descending")),
    tooltip=["roaster", "name", "price_per_kg"]), width="stretch")

# ----- 2. median price by origin -----
st.subheader("Median price per kg by origin")
by_origin = (d.dropna(subset=["origin"]).groupby("origin")
             .agg(price_kg=("price_per_kg", "median"), coffees=("name", "count")).reset_index())
by_origin = by_origin[by_origin.coffees >= 3]
st.altair_chart(alt.Chart(by_origin).mark_bar(color=BLUE, cornerRadiusEnd=4).encode(
    x=alt.X("price_kg:Q", title="€ / kg (median)"),
    y=alt.Y("origin:N", title=None, sort="-x"),
    tooltip=["origin", alt.Tooltip("price_kg:Q", format=".1f"), "coffees"]), width="stretch")
st.caption("Only the origins with at least 3 coffees are shown: with fewer, a median says little. "
           "\"Blend\" = a coffee that mixes several countries.")

# ----- 3. process -----
st.subheader("Median price per kg by process")
by_process = (d.dropna(subset=["process"]).groupby("process")
              .agg(price_kg=("price_per_kg", "median"), coffees=("name", "count")).reset_index())
st.altair_chart(alt.Chart(by_process).mark_bar(color=BLUE, cornerRadiusEnd=4).encode(
    x=alt.X("price_kg:Q", title="€ / kg (median)"), y=alt.Y("process:N", title=None, sort="-x"),
    tooltip=["process", alt.Tooltip("price_kg:Q", format=".1f"), "coffees"]), width="stretch")
st.markdown("\n".join(f"- **{name}**: {text}" for name, text in PROCESS_INFO.items()
                      if name in set(by_process.process)))

# ----- 4. where coffee grows, and what our roasters sell -----
st.subheader("Where coffee grows, and which origins our roasters sell")
levels = ["Well represented", f"Rare (1 to {RARE_MAX} coffees)", "Absent"]
countries_geo = alt.topo_feature(WORLD_MAP, "countries")
land = alt.Chart(countries_geo).mark_geoshape(fill=LAND, stroke="white", strokeWidth=0.5)
coffee_belt = alt.Chart(countries_geo).mark_geoshape(stroke="white", strokeWidth=0.5).transform_lookup(
    lookup="id", from_=alt.LookupData(rep, "id", ["country", "coffees", "roasters", "level"]),
).transform_filter("isValid(datum.level)").encode(
    color=alt.Color("level:N", title=None, scale=alt.Scale(domain=levels, range=[BLUE, YELLOW, RED]),
                    legend=alt.Legend(orient="top")),
    tooltip=[alt.Tooltip("country:N", title="Country"), alt.Tooltip("coffees:Q", title="Coffees"),
             alt.Tooltip("roasters:Q", title="Roasters")])
st.altair_chart((land + coffee_belt).project("equalEarth").properties(height=430), width="stretch")
st.caption("Grey: countries that grow no coffee (or that the code does not look for). "
           "A blend counts for each of its countries.")

# ----- 5. the most and the least represented origins -----
st.subheader("The most and the least represented origins")
present = rep[rep.coffees > 0]
top_n = 5


def origin_bars(table, title, x_max):
    return alt.Chart(table, title=title).mark_bar(cornerRadiusEnd=4).encode(
        x=alt.X("coffees:Q", title="Number of coffees", axis=alt.Axis(tickMinStep=1),
                scale=alt.Scale(domain=[0, x_max])),   # same scale on both sides
        y=alt.Y("country:N", title=None, sort=None),
        color=alt.Color("level:N", legend=None, scale=alt.Scale(domain=levels, range=[BLUE, YELLOW, RED])),
        tooltip=[alt.Tooltip("country:N", title="Country"), alt.Tooltip("coffees:Q", title="Coffees"),
                 alt.Tooltip("roasters:Q", title="Roasters")])


most = present.sort_values(["coffees", "roasters"], ascending=False).head(top_n)
least = present.sort_values(["coffees", "roasters", "country"]).head(top_n)
left, right = st.columns(2)
left.altair_chart(origin_bars(most, f"The {top_n} most represented", present.coffees.max()), width="stretch")
right.altair_chart(origin_bars(least, f"The {top_n} least represented", present.coffees.max()), width="stretch")
ties = (present.coffees == present.coffees.min()).sum()
absent = rep[rep.coffees == 0].country.tolist()
st.caption((f"{ties} origins are tied with {present.coffees.min()} coffee{'s' if present.coffees.min() > 1 else ''}: the chart shows the first {top_n} "
            "(fewest roasters first, then by name). " if ties > top_n else "")
           + f"Not counted here: {len(absent)} coffee countries that none of our roasters sell (in red on the map).")

st.subheader("All the data")
st.dataframe(d[["roaster", "name", "variant", "weight_g", "price", "price_per_kg", "origin", "process",
                "notes", "available", "method", "url"]], width="stretch")
