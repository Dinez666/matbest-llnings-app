"""Hämtar butiker och erbjudanden från Primat (https://primat.nu/api)."""

from datetime import timedelta

import httpx

from .priskalla import PrisFel, Regler
from .sprak import _

CHAINS = {"willys": "Willys", "coop": "Coop", "hemkop": "Hemköp", "ica": "ICA", "citygross": "City Gross"}
PAGE_SIZE = 200  # Gratisnivåns högsta antal rader per anrop.
MAX_PAGES = 10
BATCH_SIZE = 100  # Högsta antalet varor i ett anrop till /batch.
ROWS_PER_TERM = 10
MINUTE = 60  # Gränsen på 60 anrop gäller per minut, så längre än så behöver ingen vänta.
REGLER = Regler(name="Primat", quota=2000, reserve=300, least=400, together=1, offers_guess=800,
                refresh_after=timedelta(days=7), price_max_age=timedelta(days=14),
                no_hits_max_age=timedelta(days=1),  # Ett tomt svar kostar inga rader.
                cost=lambda terms, known, offers: terms * ROWS_PER_TERM + known + offers)


class PrimatError(PrisFel):
    pass


MESSAGES = {
    "invalid_api_key": "Primat godkänner inte nyckeln. Kontrollera den under Mer, Nycklar.",
    "daily_row_budget_exceeded": "Dagens gratiskvot hos Primat är slut. Försök igen i morgon.",
    "rate_limited": "För många anrop till Primat just nu. Vänta en minut och försök igen.",
}


class Primat:
    rules = REGLER

    def __init__(self, key, base_url="https://primat.nu", transport=None):
        self._key = key  # En text, eller en funktion som ger den aktuella nyckeln.
        self.http = httpx.Client(
            base_url=f"{base_url}/api/v3",
            headers={"User-Agent": "familjens-matapp/0.3"},
            timeout=60,
            transport=transport,
        )

    @property
    def key(self):
        return self._key() if callable(self._key) else self._key

    def check(self):
        """Kastar PrimatError om nyckeln inte fungerar. Kostar inget av kvoten."""
        self._get("/me")

    def rows_left(self):
        """Rader som är kvar av dagskvoten. Frågan kostar inget."""
        left = self._get("/me")["plan"].get("rows_left_today")
        return 100_000 if left is None else left  # None betyder en nivå utan dagsgräns.

    def _get(self, path, **params):
        return self._call("GET", path, params={k: v for k, v in params.items() if v is not None})

    def _call(self, method, path, **content):
        key = self.key
        if not key:
            raise PrimatError(_("Ingen Primat-nyckel är inlagd. Fyll i den under Mer, Nycklar."))
        try:
            response = self.http.request(method, path, headers={"Authorization": f"Bearer {key}"}, **content)
        except httpx.HTTPError:
            raise PrimatError(_("Det gick inte att nå Primat. Kontrollera internetanslutningen.")) from None
        try:
            body = response.json()
        except ValueError:  # Till exempel en webbsida om underhåll, som också kan ha statusen 200.
            body = None
        if response.is_success and isinstance(body, dict):
            return body
        try:
            code = body["error"]["code"]
        except (KeyError, TypeError):
            code = ""
        if code == "place_not_found":
            return None
        if code in MESSAGES:
            error = PrimatError(_(MESSAGES[code]))
            if code == "rate_limited":
                wait = response.headers.get("Retry-After", "")
                error.wait = max(1, min(int(wait), MINUTE)) if wait.isdecimal() else MINUTE
            raise error
        raise PrimatError(_("Primat svarade med ett fel ({code}).", code=f"{response.status_code} {code}".strip()))

    def stores(self):
        """Alla butiker i kedjorna ovan som har prisdata."""
        return [
            {
                "key": f"{s['chain']}:{s['store_id']}",
                "chain": s["chain"],
                "name": s["name"],
                "address": s.get("address") or "",
                "postcode": s.get("postcode") or "",
                "city": s.get("city") or "",
                "lat": (s.get("coordinates") or {}).get("latitude"),
                "lon": (s.get("coordinates") or {}).get("longitude"),
                "full": s.get("tier") == "full",
            }
            for s in self._get("/stores")["data"]
            if s["chain"] in CHAINS and s.get("available")
        ]

    def locate(self, place):
        """Koordinater för en ort eller ett postnummer, eller None."""
        found = self._get("/stores/resolve", place=place)
        return (found["place"]["latitude"], found["place"]["longitude"]) if found else None

    def search(self, term, store_key, limit=ROWS_PER_TERM):
        return self._get("/products", q=term, stores=store_key, limit=limit)["data"]

    def known(self, store_key, product_ids):
        """Dagens rader för kända varor, per varans id. Kostar en rad per vara, i stället för tio för en sökning."""
        chain, found = store_key.split(":")[0], {}
        for start in range(0, len(product_ids), BATCH_SIZE):
            lookups = [{"chain": chain, "product_id": p} for p in product_ids[start:start + BATCH_SIZE]]
            answer = self._call("POST", "/batch", json={"lookups": lookups, "stores": [store_key]})
            found |= {row["product_id"]: row for hit in answer["data"] for row in hit["results"]}
        return found

    def offers(self, store_key):
        rows, cursor = [], None
        for _page in range(MAX_PAGES):
            page = self._get("/prices", stores=store_key, offers=1, limit=PAGE_SIZE, cursor=cursor)
            rows += page["data"]
            cursor = page.get("next_cursor")
            if not cursor:
                break
        return rows
