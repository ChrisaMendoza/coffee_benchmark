"""Tests WITHOUT internet: real shapes of responses (Shopify, sitemap, PrestaShop, WooCommerce, Next.js),
saved in tests/samples/. Run: python -m pytest tests -q   (or python tests/test_offline.py)"""
import sys
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SAMPLES = Path(__file__).parent / "samples"

import mongomock  # noqa: E402

from cleaning import clean  # noqa: E402
from database import check, save  # noqa: E402
from scrapers import browser, html_jsonld, shopify, woocommerce  # noqa: E402


class FakeResponse:
    def __init__(self, text, url):
        self.text, self.url, self.status_code, self.headers = text, url, 200, {}
        self.content = text.encode()

    def json(self):
        import json
        return json.loads(self.text)


class FakeFetcher:
    """Like Fetcher, but answers with the files of samples/. An unknown URL = None (like a 404)."""
    def __init__(self, routes, robots=""):
        self.routes, self.robots, self.asked = routes, robots, []

    def get(self, url, params=None):
        key = url + ("?" + urlencode(params) if params else "")
        self.asked.append(key)
        name = self.routes.get(key)
        return FakeResponse((SAMPLES / name).read_text(encoding="utf-8"), key) if name else None

    def robots_text(self, url):
        return self.robots


def cleaned(rows):
    return [c for c in (clean(r) for r in rows) if c]


def test_shopify_products_json():
    site = {"name": "Café Coutume", "url": "https://coutumecafe.com"}
    f = FakeFetcher({"https://coutumecafe.com/products.json?limit=250&page=1": "shopify_page1.json",
                     "https://coutumecafe.com/products.json?limit=250&page=2": "shopify_page2.json"})
    rows = shopify.scrape(site, f)
    assert len(rows) == 5                                   # 2 + 1 + 1 + 1 variants
    coffees = cleaned(rows)
    assert all("Moulin" not in c["name"] for c in coffees)  # the accessory is removed
    guji = [c for c in coffees if c["name"].startswith("Éthiopie")]
    assert guji[0]["weight_g"] == 250 and guji[0]["price_per_kg"] == 58.0
    assert guji[0]["origin"] == "Ethiopia" and guji[0]["process"] == "Natural"
    assert "fraise" in guji[0]["notes"]
    assert guji[1]["grind"] == "ground" and guji[1]["weight_g"] == 1000
    colombie = [c for c in coffees if c["name"].startswith("Colombie")][0]
    assert colombie["process"] == "Washed" and colombie["weight_g"] == 250
    good, bad = check(coffees)
    assert len(bad) == 1                                    # Madagascar at 1 € for 250 g = 4 €/kg: bug -> rejected
    assert len(good) == 3


def test_shopify_falls_back_to_sitemap():
    site = {"name": "Belleville Brûlerie", "url": "https://cafesbelleville.com"}
    f = FakeFetcher({"https://cafesbelleville.com/sitemap.xml": "sitemap_index.xml",
                     "https://cafesbelleville.com/sitemap_products_1.xml?from=1&to=99": "sitemap_products.xml",
                     "https://cafesbelleville.com/products/rwanda.js": "shopify_product.js"},
                    robots=(SAMPLES / "robots_belleville.txt").read_text())
    rows = shopify.scrape(site, f)                          # /products.json -> None -> plan B
    assert len(rows) == 2                                   # rwanda only once (not the image, not /en/)
    assert rows[0]["price"] == 15.5 and rows[0]["method"] == "shopify_sitemap_js"
    c = cleaned(rows)[1]
    assert c["weight_g"] == 1000 and c["origin"] == "Rwanda" and c["process"] == "Washed"


def test_prestashop_crawl_and_jsonld():
    site = {"name": "Terres de Café", "url": "https://www.terresdecafe.com", "product_pattern": r"\.html$",
            "categories": ["https://www.terresdecafe.com/fr/13-cafes-de-specialite"], "pagination": "query"}
    base = "https://www.terresdecafe.com/fr/"
    f = FakeFetcher({base + "13-cafes-de-specialite": "prestashop_cat1.html",
                     base + "13-cafes-de-specialite?page=2": "prestashop_cat2.html",
                     base + "cafes-de-specialite/1939-cafe-kenya-kiamabara.html": "prestashop_product1.html",
                     base + "cafes-de-specialite/2001-cafe-bresil-cerrado.html": "prestashop_product2.html"})
    rows = html_jsonld.scrape(site, f)
    assert len(rows) == 2
    kenya, bresil = cleaned(rows)
    assert kenya["price"] == 19.9 and kenya["weight_g"] == 250 and kenya["available"] is True   # JSON-LD
    assert kenya["origin"] == "Kenya" and kenya["process"] == "Washed" and "cassis" in kenya["notes"]
    assert bresil["price"] == 12.4 and bresil["weight_g"] == 250                                # plan B: meta
    assert bresil["process"] == "Natural" and bresil["method"] == "html_jsonld_html"


def test_woocommerce_store_api():
    site = {"name": "Brûlerie Möka", "url": "https://www.brulerie-moka.com"}
    api = "https://www.brulerie-moka.com/wp-json/wc/store/v1/products?per_page=100&page="
    f = FakeFetcher({api + "1": "woo_page1.json", api + "2": "woo_page2.json"})
    coffees = cleaned(woocommerce.scrape(site, f))
    assert len(coffees) == 1                                # the cup is removed
    c = coffees[0]
    assert c["price"] == 11.5 and c["weight_g"] == 250 and c["price_per_kg"] == 46.0
    assert c["origin"] == "Peru" and c["process"] == "Washed"


def test_browser_finds_next_data_without_selenium():
    site = {"name": "Lomi", "url": "https://lomi.cafe/categories/cafes"}
    f = FakeFetcher({"https://lomi.cafe/categories/cafes": "lomi_page.html"})
    coffees = cleaned(browser.scrape(site, f))              # step 1 is enough: no browser
    assert len(coffees) == 2
    hambela = coffees[0]
    assert hambela["price"] == 16.0 and hambela["weight_g"] == 250   # 1600 cents -> 16 €
    assert hambela["url"] == "https://lomi.cafe/produits/ethiopie-hambela"
    assert coffees[1]["price"] == 42 and coffees[1]["origin"] == "Brazil"


def test_mongo_history():
    db = mongomock.MongoClient()["coffee"]
    site = {"name": "Café Coutume", "url": "https://coutumecafe.com"}
    f = FakeFetcher({"https://coutumecafe.com/products.json?limit=250&page=1": "shopify_page1.json",
                     "https://coutumecafe.com/products.json?limit=250&page=2": "shopify_page2.json"})
    good, _ = check(cleaned(shopify.scrape(site, f)))
    assert save(db, "run1", good) == {"new": 3, "changed": 0}
    assert save(db, "run2", good) == {"new": 0, "changed": 0}
    assert db.coffees.count_documents({}) == 3 and db.prices.count_documents({}) == 6


if __name__ == "__main__":  # run all the tests without pytest
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("OK", name)


def test_single_page_supplier_in_chf():
    from scrapers import single_page
    site = {"name": "Voghera Coffee", "url": "https://vogheracoffee.com", "role": "supplier", "to_eur": 1.07,
            "pages": [{"url": "https://vogheracoffee.com/cafe-voghera/", "kind": "roasted"},
                      {"url": "https://vogheracoffee.com/grains-verts/", "kind": "green"}]}
    f = FakeFetcher({"https://vogheracoffee.com/cafe-voghera/": "voghera_roasted.html",
                     "https://vogheracoffee.com/grains-verts/": "voghera_green.html"})
    roasted, green = cleaned(single_page.scrape(site, f))
    assert roasted["name"] == "Café torréfié de l'Itasy"
    assert roasted["price"] == 22.47 and roasted["weight_g"] == 250      # CHF 21.00 x 1.07, not the 0.00 cart
    assert roasted["price_per_kg"] == 89.88
    assert roasted["origin"] == "Madagascar" and "vanille" in roasted["notes"]
    assert roasted["role"] == "supplier" and roasted["kind"] == "roasted"
    assert green["kind"] == "green" and green["price"] == 16.05
    good, bad = check([roasted, green])
    assert len(good) == 2


def test_lomi_variants_give_the_weight():
    # Lomi (Swell): the weight is in the variant name, and variants is a dict {"count", "results"}
    import json
    from scrapers.browser import rows_from_json
    site = {"name": "Lomi"}
    data = json.load(open("tests/samples/lomi_product.json", encoding="utf-8"))
    rows = rows_from_json(data, site, "https://lomi.cafe/produits/don-alejo", "test")
    assert len(rows) == 4
    from cleaning import weight_of
    assert sorted(weight_of(r) for r in rows) == [250, 250, 2000, 2000]
