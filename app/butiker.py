"""Sökning bland butiker och urval av erbjudanden."""

import math
import re
from collections import defaultdict

NEARBY_KM = 15
MAX_RESULTS = 80
FIRST = ("kött", "kød", "fisk", "frukt", "frugt", "mejeri", "ost", "vegetariskt", "fryst", "frost")
# Ordgränsen gör att "djur" inte tar bort "Fisk & Skaldjur".
NOT_FOOD = re.compile(r"\b(?:skönhet|hygien|hem &|städ|djur|blommor|barn|fritid|tobak|kiosk|"
                      r"husholdning|personlig|dyremad|baby|bolig|elektronik|legetøj|tøj|have &)")


def distance_km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def normalize_query(text):
    text = " ".join(text.split())[:60]
    digits = text.replace(" ", "")
    return digits if re.fullmatch(r"\d{5}", digits) else text


def search(stores, query, origin, chain=""):
    """Butiker som matchar namn eller ort först, sedan de som ligger nära."""
    words = query.lower().split()
    hits = []
    for store in stores:
        if chain and store["chain"] != chain:
            continue
        text = f"{store['name']} {store['city']} {store['address']}".lower()
        named = all(word in text for word in words)
        km = None
        if origin and store["lat"] is not None and store["lon"] is not None:
            km = distance_km(origin, (store["lat"], store["lon"]))
        if named or (km is not None and km <= NEARBY_KM):
            hits.append((not named, km if km is not None else math.inf, store["name"], {**store, "km": km}))
    hits.sort(key=lambda hit: hit[:3])
    return [hit[3] for hit in hits[:MAX_RESULTS]]


def is_food(row):
    top = (row.get("category") or "").split(" > ")[0].lower()
    return not NOT_FOOD.search(top)


def group_offers(rows):
    """Matvaror per kategori: råvaror först, sedan störst kategori först."""
    groups = defaultdict(list)
    for row in rows:
        if is_food(row):
            groups[(row.get("category") or "Övrigt").split(" > ")[0]].append(row)
    for offers in groups.values():
        offers.sort(key=lambda row: row["name"].lower())

    def order(item):
        name = item[0].lower()
        rank = next((i for i, word in enumerate(FIRST) if name.startswith(word)), len(FIRST))
        return rank, -len(item[1])

    return dict(sorted(groups.items(), key=order))
