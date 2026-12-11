"""Check the numbers of the slides against the CSV exported by the pipeline,
and draw the chart for the price slide (price per kg by origin).

Usage (from the project folder):
    python check.py output/coffees.csv

Same rules as the analysis notebook: decaf coffees are left out, and a coffee
that appears twice (same roaster, same name, same weight) is counted once.
"""
import sys

import matplotlib.pyplot as plt
import pandas as pd

MIN_COFFEES_FOR_ORIGIN = 5  # below this, a median price for one origin is not reliable

path = sys.argv[1] if len(sys.argv) > 1 else "output/coffees.csv"
df = pd.read_csv(path)

print(f"Rows in the CSV: {len(df)}")
print(f"Roasters in the CSV: {df['roaster'].nunique()}")
for roaster, n in df.groupby("roaster").size().items():
    print(f"   {roaster}: {n}")

# ---- the market we analyse --------------------------------------------------
market = df[df["decaf"] == False].copy()
print(f"\nAfter removing decaf: {len(market)}")
before = len(market)
market = market.drop_duplicates(subset=["roaster", "name", "weight_g"])
print(f"After removing duplicates: {len(market)}  (dropped {before - len(market)})")
print(f"Roasters in the market: {market['roaster'].nunique()}")

# ---- origins ----------------------------------------------------------------
blends = int((market["origin"] == "Blend").sum())
known = market[market["origin"].notna() & (market["origin"] != "Blend")]
print(f"\nBlends (not an origin): {blends}")
print(f"Origin found for {len(known)} of {len(market)} coffees ({len(known) / len(market):.0%})")
print(f"Without origin: {len(market) - len(known) - blends}")

counts = known["origin"].value_counts()
print(f"\nDistinct origins: {len(counts)}")
print("Top origins (share of the whole market):")
for origin, n in counts.head(5).items():
    print(f"   {origin}: {n} ({n / len(market):.0%})")

top3 = counts.head(3).sum()
print(f"\nTop 3 together: {top3} of {len(market)} = {top3 / len(market):.1%}")

rare = counts[counts <= 2]
print(f"\nRare origins (1 or 2 coffees): {len(rare)} of {len(counts)}")
for n in (1, 2):
    names = sorted(rare[rare == n].index)
    print(f"   {n} coffee(s) each: {', '.join(names) if names else '-'}")

# ---- prices -----------------------------------------------------------------
priced = market[market["price_per_kg"].notna()]
print(f"\nPrice per kg, all coffees: median {priced['price_per_kg'].median():.2f} EUR, "
      f"min {priced['price_per_kg'].min():.2f}, max {priced['price_per_kg'].max():.2f}")

by_origin = known.groupby("origin")["price_per_kg"].agg(["median", "count"])
by_origin = by_origin[by_origin["count"] >= MIN_COFFEES_FOR_ORIGIN].sort_values("median")
print(f"\nMedian price per kg by origin (at least {MIN_COFFEES_FOR_ORIGIN} coffees), cheapest first:")
print(by_origin.round(2).to_string())
if len(by_origin):
    print(f"Cheapest origin: {by_origin.index[0]} ({by_origin['median'].iloc[0]:.2f} EUR/kg)")
    print(f"Most expensive origin: {by_origin.index[-1]} ({by_origin['median'].iloc[-1]:.2f} EUR/kg)")

# Rare origins against the dominant ones (for the question "do rare origins cost more?")
top3_names = counts.head(3).index.tolist()
rare_names = rare.index.tolist()
known = known.assign(group=known["origin"].map(
    lambda o: "top 3" if o in top3_names else ("rare" if o in rare_names else "middle")))
groups = known.groupby("group")["price_per_kg"].agg(["median", "count"]).round(2)
print("\nMedian price per kg by group:")
print(groups.to_string())

# ---- chart for the price slide: median price by origin -----------------------
fig, ax = plt.subplots(figsize=(7, 4))
ax.barh(by_origin.index, by_origin["median"], color="#8c5a2b")
for i, (v, n) in enumerate(zip(by_origin["median"], by_origin["count"])):
    ax.text(v + 1, i, f"{v:.0f} € ({n} coffees)", va="center")
ax.invert_yaxis()  # cheapest origin at the top
ax.set_xlabel("Median price per kg (€), retail, tax included")
ax.set_title("Price per kg by origin (origins with 5+ coffees)")
ax.spines[["top", "right"]].set_visible(False)
plt.tight_layout()
plt.savefig("price_per_kg_by_origin.png", dpi=200)
print("\nChart saved: price_per_kg_by_origin.png")