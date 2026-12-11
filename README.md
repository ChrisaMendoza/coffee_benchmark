# Specialty coffee roasters benchmark

Web Scraping project, ESILV M2. Chrisa Mendoza.

**The question:** which origins dominate the offer of French specialty roasters, and what is left for the less represented origins?

To answer it, I scrape the online shops of several coffee roasters. For each coffee I collect the name, the price, the weight, the availability and the description. From these I compute the price per kilo, and I extract the origin, the process and the tasting notes. Everything goes into MongoDB, then into a CSV, a Streamlit dashboard and an analysis notebook.

---

## 1. Quick start

**Only [Docker Desktop](https://www.docker.com/products/docker-desktop/) is needed.** Python is not required on your machine for this part.

```bash
git clone https://github.com/ChrisaMendoza/coffeeshop_benchmark.git
cd coffeeshop_benchmark
docker compose up -d --build        # 1st time: downloads the images, a few minutes
docker compose logs -f scraper      # follow the scraping (Ctrl+C only stops the display)
```

The scraper runs once on all the enabled websites, then stops. A full run takes **about 10 minutes**, because the code pauses between requests on purpose (see [§5](#5-responsible-scraping)). The last line of the log looks like this:

```text
done: 5 sites ok, 0 without data  | MongoDB: 211 coffees, 211 prices | output/coffees.csv: 211 rows
```

Then:

| What | Where |
|---|---|
| The dashboard | <http://localhost:8501> |
| The data (CSV) | `output/coffees.csv` |
| The full log | `output/pipeline.log` |
| The database | MongoDB Compass → `mongodb://localhost:27018`, database `coffee` |
| Chrome working (Lomi only) | <http://localhost:7900>, password `secret` |

To stop everything: `docker compose down`. The data stays in the Docker volume `mongo-data`.

### Other useful commands

```bash
docker compose run --rm scraper                             # a new scrape (ex: the next day -> price history)
docker compose run --rm -e SITES=cafeotheque scraper        # only one website
docker compose run --rm -e SITES=moka,lomi scraper          # only some websites
docker compose run --rm --build scraper                     # after changing a .py file (the code is copied into the image)
docker compose down -v                                      # stop AND delete the database
```

`sites.yaml` is mounted in the container: enabling or disabling a website does not need a rebuild. The `.py` files are copied into the image: after changing one, add `--build`.

---

## 2. The websites and the technique used for each one

Each website is built differently, so each needed a different technique. I followed the rule from the lectures: **the cheapest source first, the browser last.**

| Roaster | Platform | Technique | File | Status (Dec. 2026) |
|---|---|---|---|---|
| Terres de Café | PrestaShop | Crawl of the category pages with pagination, then the schema.org JSON-LD of each product page | `scrapers/html_jsonld.py` | ✅ 50 coffees |
| Cafés Richard | PrestaShop | Same. Industrial brand, used as a point of comparison | `scrapers/html_jsonld.py` | ✅ 46 coffees |
| Brûlerie Möka | WooCommerce | Public Store API `/wp-json/wc/store/v1/products`, else HTML + JSON-LD | `scrapers/woocommerce.py` | ✅ 70 coffees |
| La Caféothèque | WooCommerce | Same | `scrapers/woocommerce.py` | ✅ 18 coffees |
| Lomi | Next.js (JavaScript) | Selenium renders the category page to find the product links, then each product page is read with requests (embedded JSON, the weight is in the variants) | `scrapers/browser.py` | ✅ 27 coffees |
| Loutsa | Shopify | Hidden API `/products.json`, else plan B: robots.txt → sitemap.xml → `<product>.js` | `scrapers/shopify.py` | ⛔ blocked, disabled |
| Belleville Brûlerie | Shopify | Same | `scrapers/shopify.py` | ⛔ blocked, disabled |
| Café Coutume | Shopify | Same | `scrapers/shopify.py` | ⛔ blocked, disabled |

**Why the Shopify websites are blocked.** Since late 2026, Shopify (behind Cloudflare) answers `429 Too Many Requests` to every robot that is not signed with *Web Bot Auth*, the header `accept-signature: ... tag="web-bot-auth"`. It is not a speed problem: waiting changes nothing. I could pretend to be Chrome with a fake User-Agent, but the website clearly said no to robots, so I do not. The fetcher detects this signal and skips the website after **one** request. The Shopify scraper is kept and is still tested offline (`tests/samples/shopify_*`): it worked before this change and will work again on any Shopify shop that accepts robots.

Two websites are configured but disabled in `sites.yaml`: Noir (Shopify, so very likely blocked too) and Bel Horizon (WooCommerce). The `single_page` method is for a small shop without an API or JSON-LD: a fixed list of product pages read with BeautifulSoup.

---

## 3. How the project is organised

```text
coffee-benchmark/
├── compose.yaml          # the 4 services: mongo, chrome, scraper, dashboard (no separate Dockerfile)
├── sites.yaml            # the list of websites and how to scrape each one
├── main.py               # the pipeline: for each website -> scrape -> clean -> check -> save -> CSV
├── fetcher.py            # polite downloads: robots.txt, honest User-Agent, pauses, retries, 429 handling
├── scrapers/
│   ├── shopify.py        # /products.json, plan B sitemap + .js
│   ├── html_jsonld.py    # crawler for category pages + schema.org JSON-LD
│   ├── woocommerce.py    # WooCommerce Store API, plan B html_jsonld
│   ├── browser.py        # JavaScript websites: raw HTML, then Selenium
│   ├── single_page.py    # a fixed list of product pages
│   └── common.py         # shared helpers (HTML -> text, JSON-LD, embedded JSON)
├── cleaning.py           # what is coffee, weight, price per kg, origin, process, tasting notes
├── database.py           # pydantic validation, MongoDB (coffees + price history), CSV export
├── dashboard/app.py      # Streamlit dashboard
├── analysis.ipynb        # the analysis that answers the question
├── tests/                # offline tests with saved responses
├── PRESENTATION.md       # the text of the 7-minute oral presentation
└── output/               # created by the run: coffees.csv + pipeline.log (not in git)
```

---

## 4. The pipeline

It follows an ETL pattern (`main.py`):

1. **Extract.** The scraper chosen by `method` in `sites.yaml` returns raw rows. Every raw response is also saved in the MongoDB collection `raw`. If a cleaning rule is wrong, everything can be computed again without scraping again.
2. **Transform.** `cleaning.py` removes what is not coffee (capsules, tea, gift cards, accessories…). It reads the weight, computes the price per kilo, and finds the origin, the process and the tasting notes. The websites are in French, so the code looks for French and English words and saves English labels.
3. **Validate.** `database.py` checks each coffee with pydantic. A row with no weight or an absurd price per kilo (under 10 €/kg or over 600 €/kg) is rejected and shown in the log. This is why workshops and training modules (no weight) end up in "rejected".
4. **Load.** MongoDB, database `coffee`:
   - `coffees`: one document per coffee, with its latest price;
   - `prices`: one document per coffee and per run, which gives the price history;
   - `raw`: the raw responses;
   - `runs`: a summary of each run.
5. **Export.** At the end, everything is written to `output/coffees.csv`.

For each website, the log gives one summary line, for example:

```text
Terres de Café: 116 raw rows, 31 not coffee, 35 rejected, 50 coffees kept (50 new, 0 price changes) | 125 requests, 331 s
```

### Configuration

| Variable (`compose.yaml`) | Default | Role |
|---|---|---|
| `SITES` | empty | Empty = the websites with `enabled: true` in `sites.yaml`. Otherwise a list of keys, ex: `moka,lomi` |
| `DELAY` | `2` | Pause between two requests, in seconds (+ 0 to 1 s at random) |
| `MONGO_URI` | `mongodb://mongo:27017` | The database |
| `SELENIUM_URL` | `http://chrome:4444` | The Chrome container |
| `KEEP_RAW` | `true` | Keep the raw responses in `raw` |

To add a website: add an entry in `sites.yaml` (`name`, `key`, `url`, `method`, and for crawled websites `categories`, `product_pattern`, `pagination`), **read its robots.txt and its terms of use first**, then set `enabled: true`.

---

## 5. Responsible scraping

1. I read the robots.txt and the terms of use of each website before scraping it. The code also checks robots.txt before every request (`fetcher.py`).
2. The User-Agent is honest and gives the name of the project: `ESILV-CoffeeBenchmark/1.0; student project`. I do not pretend to be a browser.
3. One single `requests.Session`, so one reused connection.
4. A pause of 2 to 3 seconds between two requests, with a little randomness.
5. On a `429`, the code waits for the time given in `Retry-After`. On a `5xx` error, it tries again, up to 3 times.
6. **If a website refuses robots** (`429` + `web-bot-auth`), or refuses 3 URLs in a row with `429`, the code stops asking it for the rest of the run and moves to the next website.
7. I collect no personal data. I did not take customer reviews, because they contain names. These are product data, so GDPR does not apply.

---

## 6. The analysis

The notebook `analysis.ipynb` reads `output/coffees.csv`, so **run the scraper first** (the CSV is not in git). It needs pandas, matplotlib and seaborn:

```bash
pip install pandas matplotlib seaborn jupyter
jupyter notebook analysis.ipynb
```

It answers these questions:

1. Which roasters are premium and which are affordable?
2. Which origins sell at the highest price?
3. Which origins are the most common?
4. Does the process change the price?
5. Which origins are under-represented, and how many roasters sell them?
6. How many roasters sell a coffee from Madagascar, and at what price?

Madagascar is one origin among others: it is counted like the rest, with no special treatment. The dashboard (<http://localhost:8501>) shows the same results: price per kg by roaster, by origin and by process, a world map of the coffee-growing countries (blue: well represented at our roasters, yellow: rare, red: absent), the least represented origins, and the full table.

---

## 7. Tests

The tests work **without internet and without MongoDB**. They use responses saved in `tests/samples/` for each type of website, and `mongomock` instead of a real database. They cover the Shopify API and its sitemap plan B, the PrestaShop crawl + JSON-LD, the WooCommerce API, the JavaScript websites (Next.js data and Lomi variants), the price history in MongoDB and the single-page method.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt pytest mongomock
python -m pytest tests -q          # -> 8 passed
```

---

## 8. Without Docker

Python 3.12 or later. MongoDB still runs in Docker, and Lomi still needs the Chrome container.

```bash
pip install -r requirements.txt
docker compose up -d mongo chrome
SELENIUM_URL=http://localhost:4444 python main.py
```

For this, port 4444 of `chrome` must be published in `compose.yaml` (`"127.0.0.1:4444:4444"`). Without it, everything works except Lomi.

---

## 9. Troubleshooting

| Problem | Cause and fix |
|---|---|
| I changed a `.py` file and nothing changed | The code is copied into the image. Run `docker compose run --rm --build scraper` |
| `robots refused (429 + web-bot-auth)` in the log | Normal for Shopify websites, see [§2](#2-the-websites-and-the-technique-used-for-each-one). The website is skipped |
| The scraper ends with exit code 1 | At least one website gave no data (for example a Shopify website enabled again, or a website that is down). The other websites are saved normally |
| The dashboard is empty | The scraper has not finished yet, or the database was deleted with `down -v`. Run `docker compose run --rm scraper` |
| `port is already allocated` | Port 8501, 27018 or 7900 is already used on your machine: stop the other program, or change the port in `compose.yaml` |
| `ModuleNotFoundError` in the tests | Install all of `requirements.txt` + `pytest mongomock` (see [§7](#7-tests)) |

---

## 10. Limits

1. Each website has its own structure. If a website changes its design, `sites.yaml` or the scraper has to be adapted.
2. Shopify websites now refuse robots that are not signed. Without them, the benchmark has fewer small specialty roasters than planned.
3. The origin and the process are often written as free text. I find them with regular expressions, so some coffees stay without an origin or a process.
4. For WooCommerce, the API gives the minimum price of a variable product. I match it with the smallest weight.
5. For PrestaShop, I take the weight shown by default on the product page.

## 11. Next steps

1. Find other roasters on WooCommerce, PrestaShop or custom websites to replace the blocked Shopify ones.
2. Run the scraper every day to follow price changes (the `prices` collection is ready for this).
3. Use an LLM, as in lab 5, to extract the origin and the tasting notes when the regular expressions find nothing.
