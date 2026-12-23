"""Sparar det som hämtas från Primat, så att så lite som möjligt av dagskvoten går åt."""

import threading
from datetime import datetime, timedelta, timezone

from . import inkop, installningar
from .primat import PrimatError
from .tid import SWEDEN

OFFERS_MAX_AGE = timedelta(days=7)
EXPIRED_SHARE = 0.25  # När så stor del av erbjudandena har gått ut har butiken troligen bytt kampanjer.
NAMES_MAX_AGE = timedelta(days=60)  # Sedan görs sökningen om, så att nya varor kommer med.
PRICE_MAX_AGE = timedelta(days=14)  # Äldre priser förnyas innan de används.
REFRESH_AFTER = timedelta(days=7)  # Så gamla priser förnyas i förväg.
NO_HITS_MAX_AGE = timedelta(days=1)  # Ett tomt svar kostar inga rader, så det kan provas igen.
USED_WITHIN = timedelta(days=45)
PRODUCTS_PER_TERM = 2  # Så många av de bästa varorna får nytt pris. Resten är alternativ under Byt vara.


def _expired(until, now):
    return bool(until) and datetime.fromisoformat(until.replace("Z", "+00:00")) <= now


def current(rows, now=None):
    """Erbjudandena som fortfarande gäller."""
    now = now or datetime.now(timezone.utc)
    return [row for row in rows or [] if not _expired(row.get("offer_valid_until"), now)]


def with_offers(row, offers, now):
    """En sparad vara med dagens kampanjpris, taget från de sparade erbjudandena."""
    prices, offer = row.get("prices") or {}, offers.get(row["product_id"])
    if offer:
        prices = {**prices, "regular": offer.get("price"), "member": offer.get("member_price"),
                  "multiprice": {"price": offer.get("multi_price"), "quantity": offer.get("multi_count")},
                  "member_multiprice": {"price": offer.get("member_multi_price"),
                                        "quantity": offer.get("member_multi_count")}}
    elif _expired((prices.get("offer") or {}).get("valid_until"), now):
        prices = {**prices, "member": None, "multiprice": None, "member_multiprice": None, "offer": None}
    label = offer.get("offer_label") if offer else (prices.get("offer") or {}).get("label")
    return {**row, "prices": prices, "campaign": label or bool(offer)}


class Prisdata:
    def __init__(self, lager, primat):
        self.lager, self.primat, self._fetching = lager, primat, threading.Lock()

    def _is_fresh(self, rows, saved, now):
        if saved.astimezone(SWEDEN).date() == now.astimezone(SWEDEN).date():
            return True
        if now - saved >= OFFERS_MAX_AGE:
            return False
        # Bara de som gällde vid hämtningen räknas.
        valid = current(rows, saved)
        return bool(valid) and 1 - len(current(valid, now)) / len(valid) < EXPIRED_SHARE

    def offers_are_fresh(self, store_key):
        rows, saved = self.lager.get(f"erbjudanden:{store_key}")
        return bool(saved) and self._is_fresh(rows, saved, datetime.now(timezone.utc))

    def offers(self, store_key, force=False):
        """(rader, hämtade, fel). Hämtas på nytt först när kampanjerna har bytts, eller med force."""
        key, now = f"erbjudanden:{store_key}", datetime.now(timezone.utc)
        with self._fetching:
            rows, saved = self.lager.get(key)
            if saved and not force and self._is_fresh(rows, saved, now):
                return rows, saved, None
            try:
                fresh = self.primat.offers(store_key)
            except PrimatError as error:
                return rows, saved, str(error)
            self.lager.set(key, fresh)
            return fresh, now, None


class Varusok:
    """Butikens varor per sökord.

    Den första sökningen hämtar namn, förpackning och pris. Sedan hämtas bara nya priser, på varornas
    artikelnummer, och kampanjpriserna tas från de sparade erbjudandena.
    """

    _saving = threading.Lock()

    def __init__(self, lager, primat, store_key):
        self.lager, self.primat, self.store_key = lager, primat, store_key
        self.key, self.now, self.error, self.changed = f"sok:{store_key}", datetime.now(timezone.utc), "", {}
        self.saved = self._load()
        self.offers = {row["product_id"]: row for row in current(lager.value(f"erbjudanden:{store_key}"), self.now)
                       if row.get("product_id")}
        self.family = installningar.load(lager) or {}
        self.chosen = set(lager.value("varuval", {}).get(store_key, {}).values())

    def _load(self):
        """tid är prisernas ålder och sokt är när sökningen gjordes."""
        return {term: hit for term, hit in self.lager.value(self.key, {}).items()
                if self._age(hit.get("sokt") or hit["tid"]) < (NAMES_MAX_AGE if hit["varor"] else REFRESH_AFTER)}

    def _age(self, moment):
        return self.now - datetime.fromisoformat(moment)

    def _set(self, term, **changes):
        self.saved[term] = self.changed[term] = {**self.saved.get(term, {}), **changes}

    def fetch(self, term):
        """Söker på nytt. Returnerar antalet rader som gick åt."""
        try:
            rows = self.primat.search(term, self.store_key)
        except PrimatError as error:
            self.error = str(error)
            return 0
        now = self.now.isoformat()
        self._set(term, tid=now, sokt=now, varor=rows)
        return len(rows)

    def _to_refresh(self, term):
        """De varor som sannolikt hamnar på listan: de bästa träffarna och det familjen har valt själv."""
        rows = self.rows(term)
        best = inkop.options(term, 1, "g", rows, self.family.get("allergens", ()), self.family.get("other_allergies", ()))
        return {p["id"] for p in best[:PRODUCTS_PER_TERM]} | {r["product_id"] for r in rows} & self.chosen

    def refresh(self, terms, limit=None):
        """Hämtar bara nya priser på kända varor, högst limit stycken. Returnerar antalet rader som gick åt."""
        ids, included = {}, []
        for term in terms:
            wanted = dict.fromkeys([*ids, *sorted(self._to_refresh(term))])
            if limit is not None and len(wanted) > limit:
                break
            ids = wanted
            included.append(term)
        try:
            found = self.primat.known(self.store_key, list(ids)) if ids else {}
        except PrimatError as error:
            self.error = str(error)
            return 0
        for term, hit in list(self.saved.items()):
            if term in included or any(row["product_id"] in ids for row in hit["varor"]):
                # En vara som inte finns kvar i svaret har utgått ur butiken.
                rows = [found.get(row["product_id"], row) for row in hit["varor"]
                        if row["product_id"] in found or row["product_id"] not in ids]
                self._set(term, varor=rows, **({"tid": self.now.isoformat()} if term in included else {}))
        return len(found)

    def prepare(self, terms):
        """Förnyar gamla priser i ett enda anrop innan listan byggs."""
        old = [term for term in dict.fromkeys(t.lower() for t in terms)
               if term in self.saved and self.saved[term]["varor"] and self._age(self.saved[term]["tid"]) >= PRICE_MAX_AGE]
        if old:
            self.refresh(old)

    def __call__(self, term):
        """Butikens varor, eller None när Primat inte svarar."""
        term = term.lower()
        hit = self.saved.get(term)
        if not hit or (not hit["varor"] and self._age(hit["tid"]) >= NO_HITS_MAX_AGE):
            if not self.error:
                self.fetch(term)
            if term not in self.saved:
                return None
        self._set(term, anvand=self.now.isoformat())
        return self.rows(term)

    def rows(self, term):
        return [with_offers(row, self.offers, self.now) for row in self.saved[term]["varor"]]

    def due(self, common):
        """(alla sökord på prislistan, de som saknas, de som bara behöver nya priser). Familjens egna först."""
        used = [term for term, hit in self.saved.items() if hit.get("anvand") and self._age(hit["anvand"]) < USED_WITHIN]
        terms = list(dict.fromkeys([*used, *common]))
        return (terms, [t for t in terms if t not in self.saved],
                [t for t in terms if t in self.saved and self._age(self.saved[t]["tid"]) > REFRESH_AFTER])

    def save(self):
        """Sparar bara det som har ändrats, så att två samtidiga sökningar inte skriver över varandra."""
        with self._saving:
            self.lager.set(self.key, {**self._load(), **self.changed})
        self.changed = {}
