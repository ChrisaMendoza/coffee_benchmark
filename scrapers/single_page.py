"""A small shop with one product per page and no API, no JSON-LD (Voghera Coffee, WordPress + Elementor).
We read a fixed list of pages: JSON-LD first if there is some, else the page text with BeautifulSoup
(title, price next to its currency, weight). Prices in another currency are converted to euros."""
import logging
import re

from bs4 import BeautifulSoup

from cleaning import parse_grams

from . import html_jsonld

log = logging.getLogger("coffee")

PRICE = re.compile(r"(?:(CHF|€|EUR)\s*(\d+(?:[.,]\d{1,2})?))|(?:(\d+(?:[.,]\d{1,2})?)\s*(CHF|€|EUR))")


def first_price(text):
    """'CHF 21.00' or '21,00 CHF' -> 21.0. The first price above 0 (the empty cart shows 0.00)."""
    for m in PRICE.finditer(text):
        value = float((m.group(2) or m.group(3)).replace(",", "."))
        if value > 0:
            return value
    return None


def page_rows(html, url, site, kind):
    soup = BeautifulSoup(html, "lxml")
    rows = html_jsonld.product_rows_from_page(html, url, site, method="single_page")
    if not rows:
        for tag in soup(["script", "style", "nav", "header", "footer", "noscript"]):
            tag.decompose()                         # keep only the content of the page
        title = soup.find(["h1", "h2"])
        og = soup.find("meta", property="og:title")
        name = title.get_text(" ", strip=True) if title else (og["content"] if og else "")
        text = soup.get_text(" ", strip=True)
        price = first_price(text)
        if not name or price is None:
            log.warning("%s: no name or price found on %s", site["name"], url)
            return []
        rows = [{"roaster": site["name"], "name": name, "variant": "", "price": price, "available": None,
                 "grams": parse_grams(text), "description": text[:3000], "categories": "", "url": url,
                 "method": "single_page_html"}]
    rate = float(site.get("to_eur", 1))             # ex: CHF -> EUR, set in sites.yaml
    for row in rows:
        row["price"] = round(row["price"] * rate, 2)
        row["role"] = site.get("role", "competitor")
        row["kind"] = kind
    return rows


def scrape(site, fetcher):
    rows = []
    for page in site.get("pages", []):
        r = fetcher.get(page["url"])
        if r is not None:
            rows += page_rows(r.text, page["url"], site, page.get("kind", "roasted"))
    return rows
