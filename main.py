"""Specialty coffee roasters benchmark: scrape -> clean -> check -> MongoDB -> CSV.

Locally: MongoDB must be running (docker compose up -d mongo), then `python main.py`.
In Docker: `docker compose up -d --build` (see README.md).
Result: MongoDB (database "coffee"), output/coffees.csv and output/pipeline.log.
"""
import logging
import os
import time
from pathlib import Path

import yaml

from cleaning import clean
from database import check, export_csv, open_database, raw_saver, save
from fetcher import Fetcher
from scrapers import browser, html_jsonld, shopify, single_page, woocommerce

SCRAPERS = {"shopify": shopify, "html_jsonld": html_jsonld, "woocommerce": woocommerce, "browser": browser,
            "single_page": single_page}

# ----- Settings (in Docker, compose.yaml gives them) -----
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27018")
SITES = os.getenv("SITES", "")                 # ex: "coutume,lomi"; empty = the enabled sites of sites.yaml
DELAY = float(os.getenv("DELAY", "2"))         # seconds between two requests
KEEP_RAW = os.getenv("KEEP_RAW", "true") == "true"
OUTPUT = Path(__file__).parent / "output"
OUTPUT.mkdir(exist_ok=True)

# ----- a logger, not print (lab 4 lesson 5): on the screen AND in output/pipeline.log -----
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                    handlers=[logging.StreamHandler(), logging.FileHandler(OUTPUT / "pipeline.log", encoding="utf-8")])
log = logging.getLogger("coffee")


def load_sites():
    sites = yaml.safe_load(open(Path(__file__).parent / "sites.yaml", encoding="utf-8"))["sites"]
    if SITES.strip():
        wanted = [s.strip() for s in SITES.split(",")]
        return [s for s in sites if s["key"] in wanted]
    return [s for s in sites if s.get("enabled")]


def run():
    run_id = time.strftime("%Y-%m-%d %H:%M")
    db = open_database(MONGO_URI)
    fetcher = Fetcher(delay=DELAY, save_raw=raw_saver(db) if KEEP_RAW else None)
    sites = load_sites()
    log.info("run %s: %d sites -> %s", run_id, len(sites), ", ".join(s["key"] for s in sites))

    summary = []
    for site in sites:
        start, before = time.time(), fetcher.nb_requests
        fetcher.site = site["key"]
        try:
            rows = SCRAPERS[site["method"]].scrape(site, fetcher)
        except Exception:
            log.exception("%s: the scraper crashed, moving on to the next site", site["name"])
            rows = []
        cleaned = [c for c in (clean(r) for r in rows) if c is not None]
        coffees, bad = check(cleaned)
        counts = save(db, run_id, coffees)
        for row, field in bad[:5]:                       # show a few rejected rows to understand why
            log.info("   rejected (%s): %s | %s | %s €", field[0] if field else "?", row["name"][:40],
                     row.get("variant", "")[:20], row.get("price"))
        line = (f"{site['name']}: {len(rows)} raw rows, {len(rows) - len(cleaned)} not coffee, "
                f"{len(bad)} rejected, {len(coffees)} coffees kept ({counts['new']} new, "
                f"{counts['changed']} price changes) | {fetcher.nb_requests - before} requests, "
                f"{time.time() - start:.0f} s")
        log.info(line)
        summary.append({"site": site["key"], "ok": len(coffees) > 0, "coffees": len(coffees)})

    db.runs.insert_one({"run_id": run_id, "sites": summary})
    n = export_csv(db, OUTPUT / "coffees.csv")
    failed = [s["site"] for s in summary if not s["ok"]]
    log.info("done: %d sites ok, %d without data %s | MongoDB: %d coffees, %d prices | output/coffees.csv: %d rows",
             len(summary) - len(failed), len(failed), failed or "", db.coffees.count_documents({}),
             db.prices.count_documents({}), n)
    return failed


if __name__ == "__main__":
    raise SystemExit(1 if run() else 0)                  # exit code 1 = at least one site without data
