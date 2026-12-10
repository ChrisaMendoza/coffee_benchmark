"""Small tools shared by the scrapers: HTML -> text, JSON-LD, prices."""
import json
import re

from bs4 import BeautifulSoup


def html_to_text(html):
    """'<p>Notes: <b>cocoa</b></p>' -> 'Notes: cocoa'"""
    if not html:
        return ""
    return BeautifulSoup(html, "lxml").get_text(" ", strip=True)


def to_float(value):
    """'14,50 €' / '14.50' / 14.5 -> 14.5   (None if it is not a price)"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).replace("\xa0", "").replace(" ", "")
    m = re.search(r"\d+(?:[.,]\d+)?", text)
    return float(m.group().replace(",", ".")) if m else None


# ---------- JSON-LD (schema.org): the clean copy of the data that the site gives to Google ----------
def jsonld_blocks(html):
    """All the JSON-LD objects of the page, flattened (lists and @graph are unfolded)."""
    soup = BeautifulSoup(html, "lxml")
    found = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        stack = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                found.append(item)
                if "@graph" in item:
                    stack.extend(item["@graph"] if isinstance(item["@graph"], list) else [item["@graph"]])
    return found


def is_type(block, name):
    t = block.get("@type")
    return t == name or (isinstance(t, list) and name in t)


def find_product(blocks):
    """The first block of type Product (or ProductGroup), else None."""
    for block in blocks:
        if is_type(block, "Product") or is_type(block, "ProductGroup"):
            return block
    return None


def in_stock(availability):
    """'https://schema.org/InStock' -> True"""
    if availability is None:
        return None
    return "instock" in str(availability).lower().replace("_", "")


# ---------- unknown JSON (Next.js, hidden API): we look for what looks like a product ----------
NAME_KEYS = ("name", "title", "productName")
PRICE_KEYS = ("price", "amount", "unit_amount", "priceAmount", "salePrice", "calculated_price")


def euros(value):
    """A price found in an unknown JSON. Many APIs give cents (1450 = 14.50 €):
    a bag of coffee never costs 500 € or more, so a number >= 500 is read as cents."""
    if isinstance(value, list):                      # ex: "prices": [{"amount": 1450, "currency_code": "eur"}]
        return euros(value[0]) if value else None
    if isinstance(value, dict):                      # ex: {"amount": 1450, "currency_code": "eur"}
        for key in PRICE_KEYS:
            if key in value:
                return euros(value[key])
        return None
    number = to_float(value)
    if number is None:
        return None
    return round(number / 100, 2) if number >= 500 else number


def find_product_dicts(data, depth=0):
    """Walks through a JSON and keeps the dicts that have a name AND a price (or variants with prices)."""
    found = []
    if depth > 12:
        return found
    if isinstance(data, list):
        for item in data:
            found += find_product_dicts(item, depth + 1)
    elif isinstance(data, dict):
        has_name = any(isinstance(data.get(k), str) for k in NAME_KEYS)
        has_price = any(k in data for k in PRICE_KEYS) or isinstance(data.get("variants"), list)
        if has_name and has_price:
            found.append(data)
        else:
            for value in data.values():
                found += find_product_dicts(value, depth + 1)
    return found
