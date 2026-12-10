"""Keep the data: check each coffee (pydantic), then MongoDB with the price history.
The same ideas as lab 4 (lesson 5 and project 1)."""
import csv
import hashlib
import logging
from datetime import datetime, timezone

from pydantic import BaseModel, Field, ValidationError
from pymongo import MongoClient

log = logging.getLogger("coffee")


class Coffee(BaseModel):
    """What a GOOD coffee is. A row that does not match is not saved (it is logged)."""
    roaster: str
    name: str = Field(min_length=1)
    variant: str = ""
    weight_g: int = Field(ge=50, le=5000)
    price: float = Field(gt=0, lt=500)
    price_per_kg: float = Field(gt=10, lt=600)      # an absurd price per kg = parsing bug -> rejected (lecture Class 3)
    available: bool | None = None
    origin: str | None = None
    countries: str = ""
    process: str | None = None
    notes: str = ""
    decaf: bool = False
    grind: str = "beans"
    url: str = Field(pattern=r"^https?://")
    method: str
    role: str = "competitor"
    kind: str = "roasted"


def coffee_id(c):
    """A stable id: same roaster + same URL + same variant = same document."""
    return hashlib.md5(f"{c.roaster}|{c.url}|{c.variant}|{c.name}".encode()).hexdigest()[:16]


def check(rows):
    """Clean rows -> (good coffees, rejected rows). Each coffee only once."""
    good, bad, seen = [], [], set()
    for row in rows:
        try:
            coffee = Coffee(**row)
        except ValidationError as error:
            bad.append((row, error.errors()[0]["loc"]))
            continue
        key = coffee_id(coffee)
        if key not in seen:
            seen.add(key)
            good.append(coffee)
    return good, bad


def open_database(uri):
    client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    client.admin.command("ping")                           # an error at once if MongoDB is not running
    return client["coffee"]


def save(db, run_id, coffees):
    """coffees: one document per coffee, with its latest price (upsert: never a duplicate).
    prices: one document per coffee AND per run -> the price history."""
    counts = {"new": 0, "changed": 0}
    for c in coffees:
        _id = coffee_id(c)
        old = db.coffees.find_one({"_id": _id}, {"price": 1})
        if old is None:
            counts["new"] += 1
        elif old["price"] != c.price:
            counts["changed"] += 1
        db.coffees.update_one({"_id": _id},
                              {"$set": {**c.model_dump(), "last_seen": run_id},
                               "$setOnInsert": {"first_seen": run_id}},
                              upsert=True)
        db.prices.insert_one({"coffee_id": _id, "roaster": c.roaster, "run_id": run_id, "price": c.price,
                              "price_per_kg": c.price_per_kg, "available": c.available})
    return counts


def raw_saver(db):
    """Keeps the raw response of each request (ELT: if a cleaning rule was wrong,
    we compute again from the raw data without scraping again)."""
    def save_raw(site, response):
        db.raw.insert_one({"site": site, "url": response.url, "status": response.status_code,
                           "content_type": response.headers.get("Content-Type", ""),
                           "fetched_at": datetime.now(timezone.utc),
                           "body": response.text[:3_000_000]})        # a MongoDB document is limited to 16 MB
    return save_raw


def export_csv(db, path):
    """All the coffees in a CSV (for the Teams submission and the analysis)."""
    docs = list(db.coffees.find({}, {"_id": 0}))
    if not docs:
        return 0
    fields = list(Coffee.model_fields) + ["first_seen", "last_seen"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(docs)
    return len(docs)
