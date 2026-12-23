"""Steg 1: kontrollera att Primat räcker för familjens matapp.

Hämtar en butiks erbjudanden, söker 30 vanliga varor och skriver en
sammanfattning till skärmen och resultat.json. Nyckeln skrivs aldrig ut.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE_URL = os.environ.get("PRIMAT_BASE_URL", "https://primat.nu").rstrip("/")
KEY = os.environ.get("PRIMAT_API_KEY", "").strip()
CHAIN = os.environ.get("KEDJA", "willys").strip().lower()
PLACE = os.environ.get("ORT", "").strip()
STORE_NAME = os.environ.get("BUTIK", "").strip().lower()
MAX_OFFER_ROWS = 1500
HITS_PER_ITEM = 5

ITEMS = [
    "mjölk", "smör", "ägg", "ost", "yoghurt", "grädde", "havregryn", "bröd",
    "köttfärs", "kycklingfilé", "fläskfilé", "korv", "bacon", "lax", "torsk",
    "pasta", "ris", "potatis", "lök", "morötter", "broccoli", "tomat",
    "gurka", "paprika", "äpplen", "bananer", "krossade tomater",
    "kikärtor", "vetemjöl", "rapsolja",
]


class ApiError(Exception):
    pass


def get(path, **params):
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    request = urllib.request.Request(
        f"{BASE_URL}{path}" + (f"?{query}" if query else ""),
        headers={"Authorization": f"Bearer {KEY}", "User-Agent": "familjens-matapp/0.1"},
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            try:
                info = json.load(error)["error"]
            except (ValueError, KeyError, TypeError):
                info = {}
            wait = error.headers.get("Retry-After", "")
            if error.code in (429, 503) and wait.isdigit() and int(wait) <= 60 and attempt < 2:
                time.sleep(int(wait))
                continue
            raise ApiError(f"{error.code} {info.get('code', '')}: {info.get('message', '')}") from None
        except urllib.error.URLError as error:
            raise ApiError(f"Kunde inte nå {BASE_URL}: {error.reason}") from None


def rows_today():
    return get("/api/v3/me").get("plan", {}).get("rows_returned_today")


def find_store():
    stores = [s for s in get("/api/v3/stores/resolve", place=PLACE)["stores"] if s["chain"] == CHAIN]
    if not stores:
        raise ApiError(f"Ingen butik från {CHAIN} hittades nära {PLACE}.")
    if STORE_NAME:
        named = [s for s in stores if STORE_NAME in f"{s['name']} {s.get('city') or ''}".lower()]
        if not named:
            found = ", ".join(s["name"] for s in stores)
            raise ApiError(f"Ingen butik matchar BUTIK={STORE_NAME}. Hittade: {found}")
        stores = named
    full = [s for s in stores if s.get("tier") == "full"]
    return min(full or stores, key=lambda s: s["km"])


def fetch_offers(store_key):
    rows, cursor = [], None
    while len(rows) < MAX_OFFER_ROWS:
        page = get("/api/v3/prices", stores=store_key, offers=1, cursor=cursor,
                   limit=min(200, MAX_OFFER_ROWS - len(rows)))
        rows += page["data"]
        cursor = page.get("next_cursor")
        if not cursor:
            return rows, True
    return rows, False


def main():
    if not KEY or not PLACE:
        sys.exit("Fyll i PRIMAT_API_KEY och ORT i filen .env först.")
    before = rows_today()
    store = find_store()
    print(f"Butik: {store['name']} ({store['km']:.1f} km), täckning: {store.get('tier')}")

    offers, complete = fetch_offers(store["key"])
    print(f"Erbjudanden: {len(offers)}" + ("" if complete else " (fler finns, hämtningen stoppades)"))

    results = []
    for item in ITEMS:
        hits = get("/api/v3/products", q=item, stores=store["key"], limit=HITS_PER_ITEM)["data"]
        results.append({"sökord": item, "träffar": [{
            "namn": h["name"], "märke": h.get("brand"), "förpackning": h.get("package"),
            "mängd": h.get("amount"), "enhet": h.get("unit"), "streckkod": h.get("gtin"),
            "kategori": h.get("category"), "pris": h["prices"].get("effective"),
            "jämförpris": h["prices"].get("comparison"),
        } for h in hits]})
        first = results[-1]["träffar"][0] if hits else None
        print(f"  {item}: " + (f"{first['namn']}, {first['pris']} kr" if first else "INGEN TRÄFF"))

    hits = [h for r in results for h in r["träffar"]]
    after = rows_today()
    summary = {
        "butik": store["name"],
        "täckning": store.get("tier"),
        "erbjudanden": len(offers),
        "alla_erbjudanden_hämtade": complete,
        "varor_med_träff": sum(bool(r["träffar"]) for r in results),
        "varor_sökta": len(ITEMS),
        "träffar_med_streckkod": sum(bool(h["streckkod"]) for h in hits),
        "träffar_med_mängd": sum(h["mängd"] is not None or bool(h["förpackning"]) for h in hits),
        "träffar_totalt": len(hits),
        "rader_använda": after - before if None not in (before, after) else None,
    }
    Path(__file__).with_name("resultat.json").write_text(json.dumps(
        {"sammanfattning": summary, "varor": results, "erbjudanden": offers},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nSammanfattning")
    for name, value in summary.items():
        print(f"  {name.replace('_', ' ')}: {value}")


if __name__ == "__main__":
    try:
        main()
    except ApiError as error:
        sys.exit(f"Fel från Primat: {error}")
