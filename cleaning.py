"""Clean (the T of ETL, lecture Class 3): weight, price per kg, origin, process, tasting notes, decaf.
Everything is done in Python BEFORE saving to MongoDB.
The websites are French, so the words we search for are French (and English); the labels we save are English."""
import re
import unicodedata


def norm(text):
    """'Éthiopie Lavé' -> 'ethiopie lave' (lower case, no accents) to search more easily."""
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


# ---------- what is not coffee beans / ground coffee ----------
NOT_COFFEE = ["capsule", "dosette", "tisane", "infusion", "the vert", "the noir", "chocolat chaud", "carte cadeau",
              "gift card", "abonnement", "subscription", "tasse", "mug", "moulin", "grinder", "filtre papier",
              "filtres papier", "papier filtre", "v60", "chemex", "aeropress", "balance", "bouilloire", "kettle",
              "coffret", "kit", "accessoire", "machine", "t-shirt", "sweat", "tote", "atelier", "formation",
              "workshop", "masterclass", "sirop", "biscuit", "gateau", "echantillon", "cafetiere", "gourde",
              "thermos", "bon cadeau", "e-carte", "cold brew en bouteille", "canette"]


def is_coffee(row):
    text = norm(" ".join([row.get("name", ""), row.get("categories", "")]))
    return not any(re.search(rf"\b{re.escape(word)}s?\b", text) for word in NOT_COFFEE)


# ---------- weight ----------
WEIGHT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(kg|kilos?|g|gr|grammes?)\b", re.I)


def parse_grams(*texts):
    """'250g' -> 250, '1 kg' -> 1000, '1,5kg' -> 1500. We look at the variant, then at the name."""
    for text in texts:
        m = WEIGHT.search(text or "")
        if m:
            value = float(m.group(1).replace(",", "."))
            grams = value * 1000 if m.group(2).lower().startswith("k") else value
            if 50 <= grams <= 5000:                     # a real bag of coffee
                return int(grams)
    return None


def weight_of(row):
    grams = parse_grams(row.get("variant"), row.get("name"))
    if grams is None and row.get("grams"):              # Shopify sometimes gives the weight in grams
        g = int(float(row["grams"]))
        grams = g if 50 <= g <= 5000 else None
    return grams


# ---------- origin: English label -> words to look for (French, English, regions) ----------
ORIGINS = {
    "Ethiopia": ["ethiopie", "ethiopia", "yirgacheffe", "yirgachefe", "sidamo", "guji", "harrar", "limu", "djimmah"],
    "Kenya": ["kenya"], "Colombia": ["colombie", "colombia"], "Brazil": ["bresil", "brazil", "brasil"],
    "Peru": ["perou", "peru"], "Guatemala": ["guatemala"], "Honduras": ["honduras"], "Costa Rica": ["costa rica"],
    "El Salvador": ["salvador"], "Nicaragua": ["nicaragua"], "Panama": ["panama"], "Mexico": ["mexique", "mexico"],
    "Bolivia": ["bolivie", "bolivia"], "Ecuador": ["equateur", "ecuador"], "Rwanda": ["rwanda"],
    "Burundi": ["burundi"], "Tanzania": ["tanzanie", "tanzania"], "Uganda": ["ouganda", "uganda"],
    "DR Congo": ["congo", "rdc", "kivu"], "Madagascar": ["madagascar", "malgache"], "Yemen": ["yemen", "moka mattari"],
    "India": ["inde", "india", "mysore", "araku"], "Indonesia": ["indonesie", "indonesia", "sumatra", "java",
                                                                 "sulawesi", "bali", "flores"],
    "Papua New Guinea": ["papouasie", "papua"], "Vietnam": ["vietnam"], "China": ["chine", "china", "yunnan"],
    "Laos": ["laos"], "Thailand": ["thailande", "thailand"], "Philippines": ["philippines"],
    "Myanmar": ["myanmar", "birmanie"], "Jamaica": ["jamaique", "jamaica", "blue mountain"],
    "Haiti": ["haiti"], "Cuba": ["cuba"], "Dominican Republic": ["dominicaine", "dominican"],
    "Malawi": ["malawi"], "Zambia": ["zambie", "zambia"], "Cameroon": ["cameroun", "cameroon"],
    "Timor": ["timor"], "Hawaii": ["hawai", "kona"], "Venezuela": ["venezuela"],
}


def find_countries(text):
    text = norm(text)
    return [country for country, words in ORIGINS.items()
            if any(re.search(rf"\b{re.escape(w)}\b", text) for w in words)]


def origin_of(row):
    """In the name first (the most reliable), else in the description.
    Several countries, or the word assemblage/blend/melange -> 'Blend'."""
    name = norm(row.get("name", ""))
    countries = find_countries(name)
    blend = bool(re.search(r"\b(assemblage|blend|melange)\b", name))
    if not countries and not blend:
        countries = find_countries(row.get("description", ""))[:3]
        if len(countries) > 1:                          # in a description, several countries = often a blend
            blend = True
    if blend or len(countries) > 1:
        return "Blend", ", ".join(countries)
    if countries:
        return countries[0], countries[0]
    return None, ""


# ---------- process ----------
PROCESS = [
    ("Carbonic maceration", r"maceration carbonique|carbonic"),
    ("Anaerobic", r"anaerob\w*"),
    ("Honey", r"\bhoney\b|pulped natural|semi[- ]lave"),
    ("Natural", r"\b(nature|naturel|natural|sec)\b"),
    ("Washed", r"\b(lave|lavee|washed)\b"),
]


def process_of(row):
    """In the name we accept the word alone ("Guji Nature"). In the description, "nature" or "sec" are too
    common in French: we want a context ("process : nature", "traitement naturel"). Unambiguous words
    (lavé, washed, natural, honey, anaérobie) are enough on their own."""
    name = norm(row.get("name", "") + " " + row.get("variant", ""))
    for label, pattern in PROCESS:
        if re.search(pattern, name):
            return label
    desc = norm(row.get("description", ""))
    for label, pattern in PROCESS:
        context = rf"(process|procede|traitement|methode|preparation|post[- ]recolte)\W{{1,4}}(\w+\W+){{0,3}}?({pattern})"
        if re.search(context, desc):
            return label
    for label, pattern in [("Anaerobic", r"anaerob\w*"), ("Honey", r"\bhoney\b"), ("Natural", r"\bnatural\b"),
                           ("Washed", r"\b(lave|lavee|washed)\b"), ("Carbonic maceration", r"maceration carbonique")]:
        if re.search(pattern, desc):
            return label
    return None


# ---------- tasting notes (kept in the site's language) ----------
NOTE_WORDS = ["chocolat", "cacao", "caramel", "noisette", "amande", "miel", "vanille", "fruits rouges", "fruits jaunes",
              "fruits noirs", "fruits exotiques", "agrumes", "citron", "orange", "bergamote", "pamplemousse", "peche",
              "abricot", "fraise", "framboise", "cassis", "myrtille", "cerise", "pomme", "poire", "raisin", "prune",
              "mangue", "ananas", "fruit de la passion", "floral", "jasmin", "rose", "the noir", "epices", "cannelle",
              "tabac", "boise", "sucre de canne", "melasse", "datte", "figue", "rhum", "vin", "biscuit", "praline"]


def notes_of(row):
    """'Notes : cacao, cerise' -> 'cacao, cerise'. Else: the known aroma words found in the text."""
    text = row.get("description", "")
    m = re.search(r"(notes?(?: de d[ée]gustation)?|en tasse|ar[ôo]mes?|profil|tasting notes?)\s*:\s*([^.\n|]{3,120})",
                  text, re.I)
    if m:
        return m.group(2).strip(" ,;")
    found = [w for w in NOTE_WORDS if re.search(rf"\b{w}s?\b", norm(text))]
    return ", ".join(found[:6])


def clean(row):
    """One raw row -> one clean row (or None if it is not coffee)."""
    if not is_coffee(row):
        return None
    grams = weight_of(row)
    origin, countries = origin_of(row)
    variant = norm(row.get("variant", ""))
    return {
        "roaster": row["roaster"],
        "name": row["name"].strip(),
        "variant": (row.get("variant") or "").strip(),
        "weight_g": grams,
        "price": round(row["price"], 2),
        "price_per_kg": round(row["price"] / grams * 1000, 2) if grams else None,
        "available": row.get("available"),
        "origin": origin,
        "countries": countries,
        "process": process_of(row),
        "notes": notes_of(row),
        "decaf": bool(re.search(r"\b(deca|decafeine|decaf|sans cafeine|swiss water)\b", norm(row["name"]))),
        "grind": "ground" if re.search(r"moulu|mouture|ground", variant) and "grain" not in variant else "beans",
        "url": row["url"],
        "method": row["method"],
        "role": row.get("role", "competitor"),         # competitor = a roaster; supplier = the Malagasy reference
        "kind": row.get("kind", "roasted"),            # roasted or green beans
    }
