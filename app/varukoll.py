"""Slår upp varorna på listan i Open Food Facts. Svaret kan ge en varning, men aldrig frikänna en vara."""

import threading
import time
from datetime import datetime, timedelta, timezone

import httpx

from . import allergier, inkop
from .sprak import _

URL = "https://world.openfoodfacts.org/api/v2/product/{}.json"
KEY = "streckkoder"
PAUSE = 5  # Sekunder. Open Food Facts tillåter högst 15 uppslag i minuten.
PATIENCE = 4  # Så länge får den som byter vara vänta på svar.
SCANNED = "skannade"  # Det familjen har kallat varor som någon har skannat.
KEEP = timedelta(days=30)  # Innehållet i en vara kan ändras, så sedan frågar appen igen.
KEEP_EMPTY = timedelta(days=1)  # En vara utan uppgifter kan ha fått dem i morgon.
TAGS = {
    "gluten": "en:gluten", "kraftdjur": "en:crustaceans", "agg": "en:eggs", "fisk": "en:fish",
    "jordnotter": "en:peanuts", "soja": "en:soybeans", "mjolk": "en:milk", "notter": "en:nuts",
    "selleri": "en:celery", "senap": "en:mustard", "sesam": "en:sesame-seeds",
    "sulfit": "en:sulphur-dioxide-and-sulphites", "lupin": "en:lupin", "blotdjur": "en:molluscs",
}


def _code(item):
    """Streckkoden för varan som är vald, eller None."""
    gtin = str((next(iter(item.get("products") or []), {})).get("gtin") or "")
    return str(int(gtin)) if gtin.isdecimal() else None


class Varukoll:
    def __init__(self, lager, http, pause=PAUSE):
        self.lager, self.http, self.pause, self._saving = lager, http, pause, threading.Lock()

    def _saved(self):
        """Svaren som fortfarande gäller. Det som en äldre version sparade saknar tid och hoppas över."""
        now = datetime.now(timezone.utc)
        return {code: hit for code, hit in self.lager.value(KEY, {}).items() if isinstance(hit, dict)
                and now - datetime.fromisoformat(hit["tid"]) < (KEEP_EMPTY if hit["allergener"] is None else KEEP)}

    def _look_up(self, code, timeout=15):
        """Sparar varans allergener, eller None när uppgifter saknas. Ett uteblivet svar sparas inte, så att det provas igen."""
        try:
            response = self.http.get(URL.format(code), params={"fields": "code,allergens_tags,traces_tags,ingredients_text"},
                                     headers={"User-Agent": "familjens-matapp/0.3"}, timeout=timeout)
            if not response.is_success and response.status_code != 404:
                return
            product = response.json().get("product") or {} if response.is_success else {}
        except (httpx.HTTPError, ValueError, AttributeError):  # Tjänsten är ett tillägg och får aldrig stoppa inköpslistan.
            return
        tags = {*(product.get("allergens_tags") or []), *(product.get("traces_tags") or [])}
        # Utan innehållsförteckning betyder en tom lista bara att ingen har fyllt i den.
        found = [key for key, tag in TAGS.items() if tag in tags] if tags or product.get("ingredients_text") else None
        with self._saving:
            self.lager.set(KEY, {**self._saved(), code: {"tid": datetime.now(timezone.utc).isoformat(), "allergener": found}})

    # Skannade streckkoder

    def product(self, code, store):
        """Namn och mängd för en streckkod: det familjen själv har skrivit, butikens uppgifter eller Open Food Facts."""
        code = str(int(code))
        known = self.lager.value(SCANNED, {}).get(code)
        if known:
            return known
        key = (store or {}).get("key")
        rows = [row for hit in self.lager.value(f"sok:{key}", {}).values() for row in hit["varor"]]
        for row in rows + (self.lager.value(f"erbjudanden:{key}") or []):
            gtin = str(row.get("gtin") or "")
            if gtin.isdecimal() and str(int(gtin)) == code:
                return self._described(row["name"], row.get("amount"), row.get("unit"))
        try:
            response = self.http.get(URL.format(code), timeout=PATIENCE, headers={"User-Agent": "familjens-matapp/0.3"}, params={
                "fields": "code,product_name,product_name_sv,product_quantity,product_quantity_unit"})
            found = response.json().get("product") or {} if response.is_success else {}
            return self._described(found.get("product_name_sv") or found.get("product_name"), found.get("product_quantity"),
                                   found.get("product_quantity_unit"))
        except (httpx.HTTPError, ValueError, AttributeError):  # Då får någon skriva namnet själv.
            return None

    @staticmethod
    def _described(name, size, unit):
        base = inkop.TO_BASE.get(str(unit or "").lower())
        try:
            size = float(size) * base[1] if base and size else None
        except (TypeError, ValueError):
            size = None
        return {"namn": str(name)[:60], "mangd": size, "enhet": base[0] if size else "g"} if name else None

    def remember(self, code, name, size, unit, place):
        """Nästa gång någon skannar varan är allt redan ifyllt."""
        saved = self.lager.value(SCANNED, {})
        self.lager.set(SCANNED, {**saved, str(int(code)): {"namn": name, "mangd": size, "enhet": unit, "plats": place}})

    def check(self, items, allergens, progress):
        """Slår upp det som inte redan är känt, långsamt nog för Open Food Facts gräns."""
        if not set(allergens) & set(TAGS):
            return
        saved = self._saved()
        codes = [code for code in dict.fromkeys(map(_code, items)) if code and code not in saved]
        for number, code in enumerate(codes, 1):
            progress(_("Listan är klar att använda. Kontrollerar allergener, {number} av {total}", number=number,
                       total=len(codes)))
            if number > 1:
                time.sleep(self.pause)
            self._look_up(code)

    def check_now(self, item, allergens):
        """Slår upp en vara som någon just har bytt till."""
        code = _code(item)
        if code and set(allergens) & set(TAGS) and code not in self._saved():
            self._look_up(code, PATIENCE)

    def mark(self, items, settings):
        """Märker varorna utifrån familjens allergier just nu, även om listan skapades före den senaste ändringen.

        stops är det familjen undviker, warning det som Open Food Facts anger och unchecked att uppgifter saknas.
        """
        allergens, other = settings["allergens"], settings["other_allergies"]
        looked_up, saved = [key for key in allergens if key in TAGS], self._saved()
        for item in items:
            item["stops"], item["warning"], item["unchecked"] = [], [], False
            if item["manual"] or not (allergens or other):
                continue
            product = next(iter(item.get("products") or []), {})
            verdict, item["stops"] = allergier.judge(item["name"], allergens, other, item.get("allergens", ()))
            if not item["stops"] and product:
                item["stops"] = allergier.contains(product["name"], allergier.relevant(product["name"], allergens), other)
            found = saved.get(_code(item), {}).get("allergener")
            item["warning"] = [key for key in looked_up if key in (found or ()) and key not in item["stops"]]
            # En ren råvara som potatis behöver ingen påminnelse. Rådet att läsa etiketten står ändå överst.
            item["unchecked"] = bool(product and looked_up) and found is None and verdict != "känd"
        return items
