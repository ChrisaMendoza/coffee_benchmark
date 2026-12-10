"""Shopify. Plan A: the hidden API /products.json (lab 2, Shopify bonus).
Plan B if it is closed: robots.txt -> sitemap.xml -> products sitemap -> <product url>.js (lab 2, Coolblue)."""
import logging
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .common import html_to_text

log = logging.getLogger("coffee")

MAX_PAGES = 10          # 10 pages x 250 products: more than enough for one roaster
MAX_SITEMAP = 150       # plan B: one request per product, so we set a limit


def scrape(site, fetcher):
    base = site["url"].rstrip("/")
    rows = from_products_json(site, base, fetcher)
    if rows is None:
        log.info("%s: /products.json closed -> plan B: sitemap + .js", site["name"])
        rows = from_sitemap(site, base, fetcher)
    return rows


# ---------- plan A ----------
def from_products_json(site, base, fetcher):
    """All the pages of /products.json. None if the endpoint does not answer JSON (blocked)."""
    rows = []
    for page in range(1, MAX_PAGES + 1):
        r = fetcher.get(f"{base}/products.json", params={"limit": 250, "page": page})
        try:
            products = r.json()["products"] if r is not None else None
        except (ValueError, KeyError):
            products = None                       # an HTML page (password, block) instead of the JSON
        if products is None:
            return None if page == 1 else rows
        if not products:                          # empty page = end of the catalogue
            break
        for p in products:
            rows += product_rows(site, base, p, prices_in_cents=False)
        log.info("%s: page %d -> %d products", site["name"], page, len(products))
    return rows


# ---------- plan B ----------
def sitemap_urls(fetcher, base):
    """robots.txt -> 'Sitemap:' lines (else /sitemap.xml) -> product sitemaps -> product URLs."""
    robots = fetcher.robots_text(base)
    sitemaps = re.findall(r"(?im)^sitemap:\s*(\S+)", robots) or [base + "/sitemap.xml"]
    host = urlsplit(base).netloc
    product_urls, seen_handles = [], set()
    to_read = list(sitemaps)
    while to_read:
        url = to_read.pop(0)
        r = fetcher.get(url)
        if r is None:
            continue
        soup = BeautifulSoup(r.content, "xml")
        # an "index" sitemap lists other sitemaps: we only keep the product ones
        for sm in soup.find_all("sitemap"):
            loc = sm.find("loc")
            if loc and "product" in loc.text:
                to_read.append(loc.text.strip())
        # a normal sitemap lists pages
        for u in soup.find_all("url"):
            loc = u.find("loc", recursive=False)
            if not loc:
                continue
            link = loc.text.strip()
            parts = urlsplit(link)
            if parts.netloc != host or "/products/" not in parts.path:
                continue                          # images (cdn.shopify.com) also contain /products/ !
            handle = parts.path.rstrip("/").split("/")[-1]
            if handle not in seen_handles:        # the same page sometimes exists in /en/, /de/ ...
                seen_handles.add(handle)
                product_urls.append(f"{base}/products/{handle}")
    return product_urls


def from_sitemap(site, base, fetcher):
    urls = sitemap_urls(fetcher, base)
    log.info("%s: %d products in the sitemap (reading the first %d)", site["name"], len(urls),
             min(len(urls), MAX_SITEMAP))
    rows = []
    for url in urls[:MAX_SITEMAP]:
        r = fetcher.get(url + ".js")             # the product JSON, used by the theme for the cart
        if r is None:
            continue
        try:
            rows += product_rows(site, base, r.json(), prices_in_cents=True)
        except ValueError:
            continue
    return rows


# ---------- one Shopify product -> one row per variant ----------
def product_rows(site, base, p, prices_in_cents):
    """products.json gives prices in euros ('14.50'), <product>.js in cents (1450)."""
    description = html_to_text(p.get("body_html") or p.get("description"))
    tags = p.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",")]
    categories = " | ".join([p.get("product_type") or p.get("type") or ""] + tags)
    rows = []
    for v in p.get("variants", []):
        price = v.get("price")
        if price is None:
            continue
        price = float(price) / 100 if prices_in_cents else float(price)
        rows.append({
            "roaster": site["name"],
            "name": p.get("title", ""),
            "variant": v.get("title") or "",
            "price": price,
            "available": v.get("available"),
            "grams": v.get("grams") or v.get("weight") or None,
            "description": description,
            "categories": categories,
            "url": f"{base}/products/{p.get('handle', '')}",
            "method": "shopify_products_json" if not prices_in_cents else "shopify_sitemap_js",
        })
    return rows
