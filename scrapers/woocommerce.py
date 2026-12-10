"""WooCommerce (WordPress). Plan A: the public "Store API" that the theme itself uses
(/wp-json/wc/store/v1/products), the equivalent of Shopify's /products.json (CM2 §8: call the hidden API).
Plan B if it is closed: HTML crawl + JSON-LD (html_jsonld.py)."""
import logging
import re

from . import html_jsonld
from .common import html_to_text

log = logging.getLogger("coffee")

MAX_PAGES = 10
ENDPOINTS = ("/wp-json/wc/store/v1/products", "/wp-json/wc/store/products")   # new and old address
WEIGHT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(kg|g)\b", re.I)


def grams(text):
    m = WEIGHT.search(text or "")
    if not m:
        return None
    value = float(m.group(1).replace(",", "."))
    return int(value * 1000) if m.group(2).lower() == "kg" else int(value)


def product_rows(site, p):
    """One WooCommerce product -> one row. Prices are in "minor units": '1450' + minor_unit 2 = 14.50 €.
    For a variable product (250 g / 1 kg), the API gives the minimum price: we match it with the smallest weight
    (it is almost always the case, and the validation rejects an absurd price per kg)."""
    prices = p.get("prices") or {}
    minor = int(prices.get("currency_minor_unit", 2))
    raw = (prices.get("price_range") or {}).get("min_amount") or prices.get("price")
    if raw in (None, ""):
        return []
    price = int(raw) / 10 ** minor
    weights = []
    for attribute in p.get("attributes", []):
        for term in attribute.get("terms", []):
            g = grams(term.get("name", ""))
            if g:
                weights.append((g, term["name"]))
    variant = min(weights)[1] if weights else ""
    categories = " | ".join(c.get("name", "") for c in p.get("categories", []))
    return [{
        "roaster": site["name"], "name": html_to_text(p.get("name", "")), "variant": variant,
        "price": price, "available": p.get("is_in_stock"), "grams": None,
        "description": html_to_text((p.get("short_description") or "") + " " + (p.get("description") or "")),
        "categories": categories, "url": p.get("permalink", ""), "method": "woocommerce_store_api",
    }]


def scrape(site, fetcher):
    base = site["url"].rstrip("/")
    for endpoint in ENDPOINTS:
        rows = []
        for page in range(1, MAX_PAGES + 1):
            r = fetcher.get(base + endpoint, params={"per_page": 100, "page": page})
            try:
                data = r.json() if r is not None else None
            except ValueError:
                data = None
            if not isinstance(data, list):
                break
            if not data:
                break
            for p in data:
                rows += product_rows(site, p)
            log.info("%s: API page %d -> %d products", site["name"], page, len(data))
        if rows:
            return rows
    log.info("%s: WooCommerce API closed -> plan B: HTML + JSON-LD", site["name"])
    return html_jsonld.scrape(site, fetcher)
