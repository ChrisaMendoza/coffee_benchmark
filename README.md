# Specialty coffee roasters benchmark

Web Scraping project, ESILV. Chrisa.

## The question

Which origins dominate the offer of French specialty roasters, and what is left for the less represented origins?

To answer it, I scrape the online shops of 7 coffee roasters. For each coffee I collect the name, the origin, the process, the tasting notes, the price, the weight and the availability. Then I compute the price per kilo so that the coffees can be compared, and I count how many coffees each origin has in the market.

## The websites and the technique used for each one

Each website needed a different technique. I followed the rule from the lectures: the cheapest source first, the browser last.

| Roaster | Platform | Technique | File |
|---|---|---|---|
| Café Coutume | Shopify | Hidden API `/products.json` | `scrapers/shopify.py` |
| Loutsa | Shopify | Hidden API `/products.json` | `scrapers/shopify.py` |
| Belleville Brûlerie | Locked Shopify | robots.txt, then sitemap.xml, then `<product>.js` | `scrapers/shopify.py` |
| Terres de Café | PrestaShop | Crawl of the category pages with pagination, then schema.org JSON-LD | `scrapers/html_jsonld.py` |
| Cafés Richard | PrestaShop | Same, this is the industrial point of comparison | `scrapers/html_jsonld.py` |
| Brûlerie Möka | WooCommerce | Public Store API, else HTML and JSON-LD | `scrapers/woocommerce.py` |
| Lomi | Next.js, JavaScript website | Raw HTML first, then Selenium with the CDP network log to find the API, then requests | `scrapers/browser.py` |

Noir, Bel Horizon and La Caféothèque are already configured in `sites.yaml` but disabled. To add them, set `enabled: true`.

## Responsible scraping

1. I read the robots.txt and the terms of use of each website before scraping it. The code also checks robots.txt before every request.
2. The User-Agent is honest and gives the name of the project. I do not pretend to be Chrome.
3. One single requests Session, so one reused connection.
4. A pause of 2 to 3 seconds between two requests. Shopify limits requests per IP across all its shops, so this matters here because 3 websites are on Shopify.
5. On a 429, the code waits for the time given in Retry-After. On a 5xx error, it tries again up to 3 times.
6. I collect no personal data. I did not take customer reviews because they contain names.

## The pipeline

The pipeline follows an ETL pattern.

1. **Extract**: the scrapers return raw rows. Every raw response is also kept in the MongoDB collection `raw`. If a cleaning rule is wrong, everything can be computed again without scraping again.
2. **Transform**: `cleaning.py` removes what is not coffee, like accessories or subscriptions. It reads the weight, computes the price per kilo, and finds the origin, the process and the tasting notes. The websites are in French, so the code searches French and English words, and saves English labels.
3. **Validation**: `database.py` checks each coffee with pydantic. An absurd price per kilo is rejected and shows up in the log.
4. **Load**: MongoDB with two main collections. `coffees` holds one document per coffee with its latest price. `prices` holds one document per coffee and per run, which gives the price history.
5. At the end, everything is exported to `output/coffees.csv`.

## Running the project

Only Docker Desktop is needed.

```
docker compose up -d --build
docker compose logs -f scraper
```

The scraper runs once on all the websites, then stops. Then:

1. The dashboard is at http://localhost:8501
2. The data can be seen in MongoDB Compass with `mongodb://localhost:27018`, database `coffee`
3. Chrome can be watched at http://localhost:7900, the password is `secret`
4. The log is in `output/pipeline.log` and the data in `output/coffees.csv`

To run a new scrape, for example the next day to get the price history:

```
docker compose run --rm scraper
```

To run only some websites, change `SITES` in `compose.yaml`, for example `SITES: "coutume,lomi"`.

To stop everything: `docker compose down`. The data stays in the volume.

## Without Docker

```
pip install -r requirements.txt
docker compose up -d mongo
python main.py
```

## Analysis

The notebook `analysis.ipynb` reads `output/coffees.csv` and answers these questions:

1. Which roasters are premium and which are affordable?
2. Which origins sell at the highest price?
3. Which origins are the most common?
4. Does the process change the price?
5. Which origins are under-represented, and how many roasters sell them?
6. How many roasters sell a coffee from Madagascar, and at what price?

Madagascar is one origin among others: it is counted like the rest, with no special treatment.

## Tests

The tests work without internet. They use responses saved in `tests/samples/` for each type of website.

```
pip install pytest mongomock
python -m pytest tests -q
```

## Limits

1. Each website has its own structure. If a website changes its design, `sites.yaml` or the scraper has to be adapted.
2. The origin and the process are sometimes written as free text. I find them with regular expressions, so some coffees stay without an origin or a process.
3. For WooCommerce, the API gives the minimum price of a variable product. I match it with the smallest weight.
4. For PrestaShop, I take the weight shown by default on the product page.

## Next steps

1. Add the 3 websites in reserve.
2. Run the scraper every day to follow the price changes.
3. Use an LLM like in lab 5 to extract the origin and the tasting notes when the regular expressions find nothing.
