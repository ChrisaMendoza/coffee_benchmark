"""Site built with JavaScript (Lomi, with Next.js). We follow the golden rule of CM2 §10.2:
from the cheapest to the most expensive, and we stop as soon as we have the data.
  1. the raw HTML with requests: is the data already inside (JSON-LD, __NEXT_DATA__)?
  2. Selenium + Chrome's network log (CDP, lab 3 lesson 2 §6): which JSON requests does the page make?
     -> we call them again ourselves with requests (lab 3 lesson 2 §7 "... and back to requests")
  3. else: the product links of the rendered page, then each product page (JSON-LD / __NEXT_DATA__)."""
import json
import logging
import os
import re
import time
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from . import html_jsonld
from .common import NAME_KEYS, euros, find_product_dicts, html_to_text, jsonld_blocks, find_product
from fetcher import USER_AGENT

log = logging.getLogger("coffee")
MAX_PRODUCTS = 120


# ---------- JSON hidden in the page ----------
def embedded_json(html):
    """The big JSON blocks of the page: __NEXT_DATA__ (Next.js) and the <script type=application/json>."""
    soup = BeautifulSoup(html, "lxml")
    blobs = []
    for tag in soup.find_all("script", attrs={"type": "application/json"}):
        try:
            blobs.append(json.loads(tag.string or ""))
        except (json.JSONDecodeError, TypeError):
            pass
    return blobs


def rows_from_json(data, site, page_url, method):
    """Unknown JSON -> rows, by looking for the dicts that have a name and a price (or variants)."""
    rows = []
    for d in find_product_dicts(data):
        name = next(d[k] for k in NAME_KEYS if isinstance(d.get(k), str))
        description = html_to_text(d.get("description") or d.get("body_html") or "")
        link = d.get("url") or d.get("permalink") or d.get("href")
        url = urljoin(page_url, link) if isinstance(link, str) else page_url
        variants = d.get("variants")
        if isinstance(variants, dict):                  # Swell (Lomi): {"count": 4, "results": [...]}
            variants = variants.get("results", [])
        if not isinstance(variants, list):
            variants = []
        if variants:
            for v in variants:
                if not isinstance(v, dict):
                    continue
                price = euros(v.get("price") or v.get("prices") or v.get("calculated_price"))
                if price:
                    rows.append({"roaster": site["name"], "name": name,
                                 "variant": v.get("title") or v.get("name") or "",
                                 "price": price, "available": v.get("available"), "grams": v.get("weight") or None,
                                 "description": description, "categories": "", "url": url, "method": method})
        else:
            price = euros(next((d[k] for k in ("price", "amount", "unit_amount", "priceAmount", "salePrice",
                                                "calculated_price") if k in d), None))
            if price:
                rows.append({"roaster": site["name"], "name": name, "variant": "", "price": price,
                             "available": d.get("available"), "grams": None, "description": description,
                             "categories": "", "url": url, "method": method})
    return rows


def rows_from_html(html, url, site, method):
    """JSON-LD first, then hidden JSON."""
    if find_product(jsonld_blocks(html)):
        return html_jsonld.product_rows_from_page(html, url, site, method=method)
    rows = []
    for blob in embedded_json(html):
        rows += rows_from_json(blob, site, url, method + "_embedded_json")
    return rows


# ---------- Selenium ----------
def make_driver():
    """Like lab 4: in Docker, the Chrome of the "chrome" container; else the Chrome of the computer."""
    from selenium import webdriver
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--window-size=1400,1000")
    options.add_argument(f"--user-agent={USER_AGENT}")
    options.set_capability("goog:loggingPrefs", {"performance": "ALL"})     # we switch on the network log
    selenium_url = os.getenv("SELENIUM_URL")
    if selenium_url:
        return webdriver.Remote(command_executor=selenium_url, options=options)
    return webdriver.Chrome(options=options)


def render_with_selenium(url, pattern):
    """Opens the page, waits, scrolls. Returns (URLs of the JSON responses, product links, rendered HTML)."""
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait

    driver = make_driver()
    try:
        driver.get(url)
        WebDriverWait(driver, 20).until(lambda d: d.execute_script("return document.readyState") == "complete")
        WebDriverWait(driver, 20).until(lambda d: len(d.find_elements(By.TAG_NAME, "a")) > 5)
        for _ in range(4):                                       # scroll to load the next products
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight)")
            time.sleep(1.5)

        # the network log: each entry is a CDP event in JSON
        json_urls = []
        for entry in (driver.get_log("performance") if hasattr(driver, "get_log") else []):
            event = json.loads(entry["message"])["message"]
            if event.get("method") != "Network.responseReceived":
                continue
            response = event["params"]["response"]
            if "json" in response.get("mimeType", "") and response["url"] not in json_urls:
                json_urls.append(response["url"])
        log.info("Selenium: %d JSON responses seen in the network", len(json_urls))

        links = []
        regex = re.compile(pattern)
        host = urlsplit(url).netloc
        for a in driver.find_elements(By.TAG_NAME, "a"):
            href = a.get_attribute("href") or ""
            if urlsplit(href).netloc == host and regex.search(urlsplit(href).path) and href not in links:
                links.append(href.split("?")[0].split("#")[0])
        return json_urls, links, driver.page_source
    finally:
        driver.quit()                                            # always close Chrome


def scrape(site, fetcher):
    url = site["url"]
    pattern = site.get("product_pattern", r"/products?/")

    # Lomi: the category page has no variants (no weight). The weight is only on each product page,
    # in pageProps.product.variants.results. So we go straight to the product pages.
    if site.get("per_product_variants"):
        return rows_from_product_pages(site, url, pattern, fetcher)

    # 1. the raw HTML
    r = fetcher.get(url)
    if r is not None:
        rows = rows_from_html(r.text, url, site, "raw_html")
        if rows:
            log.info("%s: data found in the raw HTML, no browser needed", site["name"])
            return rows

    # 2. Selenium + network
    try:
        json_urls, links, rendered = render_with_selenium(url, pattern)
    except Exception as error:
        log.exception("%s: Selenium failed", site["name"])
        return []

    rows = []
    for api_url in json_urls:
        if urlsplit(api_url).scheme not in ("http", "https"):
            continue
        r = fetcher.get(api_url)                     # "... and back to requests"
        if r is None:
            continue
        try:
            rows += rows_from_json(r.json(), site, url, "selenium_cdp_api")
        except ValueError:
            continue
    if rows:
        return rows
    rows = rows_from_html(rendered, url, site, "selenium_rendered")
    if rows:
        return rows

    # 3. each product page
    log.info("%s: %d product links in the rendered page", site["name"], len(links))
    for link in links[:MAX_PRODUCTS]:
        r = fetcher.get(link)
        if r is not None:
            rows += rows_from_html(r.text, link, site, "selenium_links")
    return rows


def rows_from_product_pages(site, url, pattern, fetcher):
    """Each product page holds its own variants (the weight). We read the embedded JSON of each page."""
    try:
        _, links, _ = render_with_selenium(url, pattern)
    except Exception as error:
        log.exception("%s: Selenium failed", site["name"])
        return []
    log.info("%s: %d product pages to read", site["name"], len(links))
    rows = []
    for link in links[:MAX_PRODUCTS]:
        r = fetcher.get(link)
        if r is None:
            continue
        for blob in embedded_json(r.text):
            rows += rows_from_json(blob, site, link, "lomi_product_page")
    return rows
