"""Hämtar danska priser och erbjudanden från Prej (https://prej.dk/api).

Gratisnivån ger 200 anrop i veckan, så varje anrop hämtar så mycket som får plats. Priserna gäller en hel kedja och
inte en enskild butik. Svaren görs om till samma form som Primats, så att resten av appen inte märker någon skillnad.
"""

import hashlib
import math
import threading
from datetime import date, datetime, timedelta, timezone

import httpx

from .priskalla import PrisFel, Regler
from .sprak import _
from .tid import SWEDEN

PREFIX = "dk:"
# Bilka och Føtex har nästan bara annat än mat i Prej. Bilkas matvaror ligger under BilkaToGo.
CHAINS = {"netto": "Netto", "rema1000": "Rema 1000", "bilkatogo": "BilkaToGo", "meny": "Meny", "spar": "Spar",
          "minkobmand": "Min Købmand", "nemlig": "Nemlig"}
# De här kedjorna finns bara med det som står i reklambladen, eller med ett litet urval.
OFFERS_ONLY = {"365discount": "365discount", "superbrugsen": "SuperBrugsen", "kvickly": "Kvickly", "brugsen": "Brugsen",
               "lidl": "Lidl"}
TERMS_PER_CALL, HITS, KNOWN_PER_CALL, OFFERS_PER_CALL, MAX_PAGES = 20, 10, 500, 100, 8
QUOTA_KEY = "prejkvot"
UNITS = {"stk": "st", "stk.": "st", "styk": "st", "pcs": "st", "piece": "st", "pieces": "st"}
COMPARED = {"g": "kg", "kg": "kg", "ml": "l", "cl": "l", "dl": "l", "l": "l", "st": "st"}


def _cost(terms, known, offers):
    """Sökningen saknar streckkod och kategori, så träffarna slås upp en gång till. Det gäller även erbjudandena."""
    offers = min(offers, MAX_PAGES * OFFERS_PER_CALL)
    return (math.ceil(terms / TERMS_PER_CALL) + math.ceil(terms * HITS / KNOWN_PER_CALL) + math.ceil(known / KNOWN_PER_CALL)
            + math.ceil(offers / OFFERS_PER_CALL) + math.ceil(offers / KNOWN_PER_CALL))


REGLER = Regler(name="Prej", quota=200, reserve=8, least=5, together=2 * TERMS_PER_CALL, offers_guess=500,
                # Ett enda anrop förnyar 500 varor, så priserna kan förnyas varje kväll.
                refresh_after=timedelta(hours=22), price_max_age=timedelta(days=2), no_hits_max_age=timedelta(days=7),
                cost=_cost)


class PrejError(PrisFel):
    pass


def _kronor(ore):
    return None if ore is None else ore / 100


def _valid_until(day):
    """Sista dagen räknas med, i dansk tid. Den är densamma som i Sverige."""
    if not day:
        return None
    midnight = datetime.combine(date.fromisoformat(day[:10]) + timedelta(days=1), datetime.min.time(), SWEDEN)
    return midnight.astimezone(timezone.utc).isoformat()


def _multi(price):
    multi = price.get("multi_buy") or {}
    return {"price": _kronor(multi["price_each"]), "quantity": multi["quantity"]} if multi else None


def _label(price):
    multi = price.get("multi_buy")
    if multi:
        return f"{multi['quantity']} for {_kronor(multi['price']):g} kr".replace(".", ",")
    return "Tilbud" if price.get("is_offer") else None


def _category(product):
    return " > ".join(filter(None, [product.get("category_name"), product.get("subcategory_name")])) or None


def _row(product, price):
    """En vara i kedjan. price är kedjans pris, i den form som Prej ger för en hel vara eller i en sökning."""
    unit = price.get("unit") or product.get("unit")
    unit = UNITS.get((unit or "").lower(), unit)
    amount = price.get("quantity") or product.get("quantity")
    # En streckkod som Prej bara har gissat sig till kan höra till en annan variant, med andra allergener.
    codes = price.get("chain_gtins") if price.get("chain_gtins_source") == "chain" else None
    compared, label = COMPARED.get((unit or "").lower()), _label(price)
    package = price.get("quantity_label") or product.get("quantity_label")
    return {
        "product_id": str(product["id"]), "name": product["name"], "brand": product.get("brand"),
        "category": _category(product), "amount": amount, "unit": unit,
        "package": package or (f"{amount:g} {unit}" if amount and unit else ""),
        "available": True, "gtin": next(iter(codes or []), None), "urls": {},
        "prices": {
            "regular": _kronor(price.get("price")), "member": None, "multiprice": _multi(price), "member_multiprice": None,
            "comparison": {"price": _kronor(price["unit_price"]), "unit": compared}
            if price.get("unit_price") and compared else None,
            "offer": {"label": label, "valid_until": _valid_until(price.get("offer_ends"))} if label else None},
    }


class Prej:
    rules = REGLER

    def __init__(self, key, lager, base_url="https://api.prej.app", transport=None):
        self._key, self.lager, self._counting = key, lager, threading.Lock()
        self.http = httpx.Client(base_url=f"{base_url}/v1", headers={"User-Agent": "familjens-matapp/0.3"}, timeout=60,
                                 transport=transport)

    @property
    def key(self):
        return self._key() if callable(self._key) else self._key

    # Kvoten

    def _owner(self):
        """Kvoten hör till nyckeln, så en ny nyckel börjar om."""
        return hashlib.sha256(self.key.encode()).hexdigest()[:12]

    def _saved(self):
        """Det som var kvar vid det senaste svaret, eller inget om kvoten har börjat om sedan dess."""
        saved = self.lager.value(QUOTA_KEY, {})
        today = datetime.now(timezone.utc).date().isoformat()
        return saved if saved.get("nyckel") == self._owner() and saved.get("till", "") > today else {}

    def _save(self, left, weekly=True):
        """Gratiskvoten börjar om natten till måndag. En betald nyckel kan ha en kvot per dygn."""
        today = datetime.now(timezone.utc).date()
        again = today + timedelta(days=7 - today.weekday() if weekly else 1)
        self.lager.set(QUOTA_KEY, {"till": again.isoformat(), "nyckel": self._owner(), "kvar": left, "vecka": weekly})

    def rows_left(self):
        """Anrop som är kvar. Prej tar betalt även för den frågan, så appen räknar själv efter varje svar."""
        return self._saved().get("kvar", REGLER.quota)

    def _count(self, response):
        """Huvudet för dygnet visar det som går att använda i dag. Med en kvot per vecka är det resten av veckans."""
        with self._counting:
            left = response.headers.get("X-RateLimit-Remaining-Day", "")
            counted = left.isdecimal()
            self._save(int(left) if counted else max(0, self.rows_left() - 1),
                       weekly=not counted or "X-RateLimit-Remaining-Week" in response.headers)

    def _spent(self, weekly):
        return PrejError(_("Veckans gratiskvot hos Prej är slut. Försök igen på måndag.") if weekly
                         else _("Dagens gratiskvot hos Prej är slut. Försök igen i morgon."))

    # Anrop

    def _get(self, path, params):
        if not self.key:
            raise PrejError(_("Ingen Prej-nyckel är inlagd. Fyll i den under Mer, Nycklar."))
        if self.rows_left() <= 0:  # Ett anrop till skulle ändå nekas.
            raise self._spent(self._saved()["vecka"])
        try:
            response = self.http.get(path, params=params, headers={"Authorization": f"Bearer {self.key}"})
        except httpx.HTTPError:
            raise PrejError(_("Det gick inte att nå Prej. Kontrollera internetanslutningen.")) from None
        if response.status_code == 401:
            raise PrejError(_("Prej godkänner inte nyckeln. Kontrollera den under Mer, Nycklar."))
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code == 429:
            if body.get("scope") == "burst":
                raise PrejError(_("För många anrop till Prej just nu. Vänta en minut och försök igen."))
            weekly = body.get("scope") != "daily"
            self._save(0, weekly)
            raise self._spent(weekly)
        self._count(response)
        if not response.is_success or not isinstance(body, dict):
            raise PrejError(_("Prej svarade med ett fel ({code}).", code=response.status_code))
        return body

    def check(self):
        """Kastar PrejError om nyckeln inte fungerar. Kostar ett anrop."""
        self._get("/chains", {})

    def _products(self, ids):
        """Hela varor per id, med streckkod, kategori och varje kedjas pris."""
        found = {}
        for start in range(0, len(ids), KNOWN_PER_CALL):
            answer = self._get("/products/batch", {"ids": ",".join(ids[start:start + KNOWN_PER_CALL])})
            found |= {str(product["id"]): product for product in answer["products"]}
        return found

    @staticmethod
    def _in_chain(product, chain):
        return next((p for p in product.get("prices") or [] if p["chain_slug"] == chain and p.get("price")), None)

    def known(self, store_key, product_ids):
        """Dagens rader för kända varor, per varans id. En vara utan pris i kedjan har utgått."""
        chain, rows = store_key.removeprefix(PREFIX), {}
        for product_id, product in self._products(product_ids).items():
            price = self._in_chain(product, chain)
            if price:
                rows[product_id] = _row(product, price)
        return rows

    def search_many(self, terms, store_key):
        """Butikens varor per sökord."""
        chain, found = store_key.removeprefix(PREFIX), {}
        for start in range(0, len(terms), TERMS_PER_CALL):
            batch = terms[start:start + TERMS_PER_CALL]
            answer = self._get("/products/search-batch", {"q": batch, "chain": chain, "grocery": "1", "limit": HITS})
            # Svaren kommer i samma ordning som frågorna.
            for term, result in zip(batch, answer["results"], strict=False):
                found[term] = [_row(product, product["chain_price"]) for product in result["products"]
                               if product.get("chain_price")]
        ids = list(dict.fromkeys(row["product_id"] for rows in found.values() for row in rows))
        try:
            whole = self.known(store_key, ids) if ids else {}
        except PrejError:  # Utan streckkod ber appen familjen att läsa etiketten.
            whole = {}
        return {term: [whole.get(row["product_id"], row) for row in rows] for term, rows in found.items()}

    def search(self, term, store_key):
        return self.search_many([term], store_key).get(term, [])

    def offers(self, store_key):
        chain, rows, page, pages = store_key.removeprefix(PREFIX), [], 1, 1
        while page <= pages:
            answer = self._get("/offers", {"chain": chain, "grocery": "1", "limit": OFFERS_PER_CALL, "page": page})
            rows += answer["offers"]
            # Hellre en del av erbjudandena än inga. Ett anrop sparas till kategorierna.
            pages = min(math.ceil(answer["total"] / OFFERS_PER_CALL), MAX_PAGES, page + max(0, self.rows_left() - 1))
            page += 1
        try:
            whole = self._products([str(row["product_id"]) for row in rows]) if rows else {}
        except PrejError:
            whole = {}
        offers = []
        for row in rows:
            multi = _multi(row) or {}
            price = _kronor(row["price"])
            offers.append({
                "product_id": str(row["product_id"]), "name": row["name"], "brand": row.get("brand"),
                "category": _category(whole.get(str(row["product_id"]), {})),
                "price": _kronor(row.get("normal_price")) or price, "current_price": price,
                "offer_price": min(price, multi.get("price", price)), "member_price": None,
                "multi_price": multi.get("price"), "multi_count": multi.get("quantity"),
                "member_multi_price": None, "member_multi_count": None,
                "offer_label": _label({**row, "is_offer": True}), "offer_valid_until": _valid_until(row.get("offer_ends")),
            })
        return offers


def stores():
    """Kedjorna i samma form som butikerna från Primat."""
    return [{"key": PREFIX + slug, "chain": slug, "name": name, "address": "", "postcode": "", "city": "",
             "lat": None, "lon": None, "full": slug in CHAINS} for slug, name in (CHAINS | OFFERS_ONLY).items()]
