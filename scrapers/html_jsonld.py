""""Classic" sites (PrestaShop, WooCommerce without API): requests + BeautifulSoup.
1. CRAWLER: go through the category pages (pagination) and collect the product page links (CM1, figure 1)
2. SCRAPER: on each product page, read the schema.org JSON-LD first (clean, does not break on a redesign),
            and only if it is missing, the HTML tags (meta, h1)."""
import logging
import re
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from .common import find_product, html_to_text, in_stock, jsonld_blocks, to_float

log = logging.getLogger("coffee")

MAX_PAGES = 15          # category pages per category
MAX_PRODUCTS = 200      # product pages per site


def clean_link(url):
    """Removes ?query and #fragment: one product page = one URL."""
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, p.path, "", ""))


def page_url(category, page, pagination):
    if page == 1:
        return category
    if pagination == "path":                         # WooCommerce: /category/page/2/
        return category.rstrip("/") + f"/page/{page}/"
    sep = "&" if "?" in category else "?"            # PrestaShop: ?page=2
    return f"{category}{sep}page={page}"


def product_links(html, page_url_, site):
    """The links of the page that look like a product page (regex product_pattern from sites.yaml)."""
    pattern = re.compile(site.get("product_pattern", r"\.html$"))
    host = urlsplit(site["url"]).netloc
    links = []
    for a in BeautifulSoup(html, "lxml").find_all("a", href=True):
        link = clean_link(urljoin(page_url_, a["href"]))
        p = urlsplit(link)
        if p.netloc == host and pattern.search(p.path) and "/content/" not in p.path and link not in links:
            links.append(link)
    return links


def crawl(site, fetcher):
    """All the product pages of the categories in sites.yaml."""
    links = []
    for category in site.get("categories", []):
        for page in range(1, MAX_PAGES + 1):
            url = page_url(category, page, site.get("pagination", "query"))
            r = fetcher.get(url)
            if r is None:
                break
            new = [link for link in product_links(r.text, url, site) if link not in links]
            log.info("%s: %s -> %d new product pages", site["name"], url, len(new))
            if not new:                                # nothing new: end of the pagination
                break
            links += new
    return links


# ---------- one product page ----------
def selected_variant_text(soup):
    """PrestaShop: the text of the options selected by default (ex: '250g', 'En grains')."""
    texts = []
    for opt in soup.select(".product-variants option[selected], .variations option[selected]"):
        texts.append(opt.get_text(strip=True))
    for inp in soup.select(".product-variants input[checked]"):
        label = inp.find_parent("label")
        if label:
            texts.append(label.get_text(" ", strip=True))
    return " / ".join(t for t in texts if t)


def product_rows_from_page(html, url, site, method="html_jsonld"):
    """One product page -> one row per offer (often only one)."""
    soup = BeautifulSoup(html, "lxml")
    blocks = jsonld_blocks(html)
    product = find_product(blocks)
    variant_text = selected_variant_text(soup)
    breadcrumb = " | ".join(a.get_text(strip=True) for a in soup.select(".breadcrumb a, nav.woocommerce-breadcrumb a"))
    rows = []

    if product:                                        # 1) JSON-LD
        name = product.get("name", "")
        description = html_to_text(product.get("description", ""))
        offers = product.get("offers") or []
        if isinstance(offers, dict):
            offers = [offers]
        # an AggregateOffer can hold the detailed offers: we unfold them
        detailed = []
        for offer in offers:
            if isinstance(offer.get("offers"), list):
                detailed += offer["offers"]
            else:
                detailed.append(offer)
        for offer in detailed:
            price = to_float(offer.get("price") or offer.get("lowPrice"))
            if price is None:
                continue
            rows.append({
                "roaster": site["name"], "name": name,
                "variant": offer.get("name") or offer.get("sku") or variant_text,
                "price": price, "available": in_stock(offer.get("availability")), "grams": None,
                "description": description, "categories": breadcrumb, "url": url, "method": method + "_jsonld",
            })
        # a ProductGroup (variants): each variant is a Product with its offers
        for variant in product.get("hasVariant", []) or []:
            for offer in ([variant.get("offers")] if isinstance(variant.get("offers"), dict) else variant.get("offers") or []):
                price = to_float(offer.get("price"))
                if price is not None:
                    rows.append({
                        "roaster": site["name"], "name": name, "variant": variant.get("name", ""),
                        "price": price, "available": in_stock(offer.get("availability")), "grams": None,
                        "description": description, "categories": breadcrumb, "url": url,
                        "method": method + "_jsonld",
                    })

    if not rows:                                       # 2) plan B: the HTML tags
        h1 = soup.find("h1")
        meta_price = (soup.find("meta", property="product:price:amount")
                      or soup.find("meta", itemprop="price")
                      or soup.find(attrs={"itemprop": "price"}))
        price = None
        if meta_price is not None:
            price = to_float(meta_price.get("content") or meta_price.get_text())
        if h1 and price is not None:
            desc_tag = soup.select_one("#description, .product-description, .woocommerce-product-details__short-description")
            rows.append({
                "roaster": site["name"], "name": h1.get_text(" ", strip=True), "variant": variant_text,
                "price": price, "available": None, "grams": None,
                "description": desc_tag.get_text(" ", strip=True) if desc_tag else "",
                "categories": breadcrumb, "url": url, "method": method + "_html",
            })
    return rows


def scrape(site, fetcher):
    links = crawl(site, fetcher)
    log.info("%s: %d product pages found (reading the first %d)", site["name"], len(links),
             min(len(links), MAX_PRODUCTS))
    rows = []
    for link in links[:MAX_PRODUCTS]:
        r = fetcher.get(link)
        if r is not None:
            rows += product_rows_from_page(r.text, link, site)
    return rows
