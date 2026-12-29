"""Låtsasversioner av Primat och AI:n, och inloggade klienter."""

import json
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai import Ai
from app.homeassistant import HomeAssistant, Notiser
from app.kalender import SWEDEN
from app.konton import Konton
from app.lager import Lager
from app.main import create_app
from app.primat import Primat

PASSWORD = "hemligt-ord"
TODAY = datetime.now(SWEDEN).date()
START = TODAY + timedelta(days=7 - TODAY.weekday())  # Nästa måndag, så att måltiderna alltid ligger framåt i tiden.
LATER = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat().replace("+00:00", "Z")
EARLIER = "2020-01-01T00:00:00Z"
FORM = {"adults": "2", "children": "3", "days": "5", "meals": ["lunch", "middag"],
        "equipment": ["ugn", "fritos"], "allergens": ["agg"], "other_allergies": "kiwi, Kiwi , <b>nät</b>"}


def store(key, name, lat, lon, **extra):
    chain, store_id = key.split(":")
    return {"chain": chain, "store_id": store_id, "name": name, "address": "Gatan 1", "city": "", "available": True,
            "tier": "full", "coordinates": {"latitude": lat, "longitude": lon}, **extra}


STORES = [
    store("willys:1001", "Willys Sävja Eken", 59.8041, 17.6735, city="Sävja"),
    store("coop:2001", "Coop Uppsala Centrum", 59.8539, 17.6396, tier="offers_only"),
    store("willys:1", "Willys Kiruna", 67.85, 20.22),
    store("lidl:1", "Lidl Uppsala", 59.858, 17.635),
]


def offer(name, category, until=LATER, **extra):
    return {"name": name, "brand": None, "category": category, "price": 30, "offer_price": 20.5, "member_price": None,
            "member_multi_price": None, "offer_label": "2 för 41", "offer_valid_until": until, **extra}


PAGES = {
    None: {"data": [offer("Falukorv", "Kött, chark & fågel > Korv"), offer("Schampo", "Hälsa & Skönhet > Hår")],
           "next_cursor": "a"},
    "a": {"data": [offer("Blandfärs", "Kött, chark & fågel > Färs"), offer("Gammal ost", "Ost", EARLIER),
                   offer("Okänd vara", None)], "next_cursor": None},
}


def product(product_id, name, price, amount=500, unit="g", category="Skafferi", **prices):
    return {"product_id": product_id, "name": name, "brand": "Märket", "category": category, "amount": amount,
            "unit": unit, "package": f"{amount} {unit}", "available": True, "gtin": f"73{product_id}",
            "urls": {"source": f"https://www.willys.se/produkt/{product_id}_ST"},
            "prices": {"regular": price, "member": None, "multiprice": None, "member_multiprice": None, **prices}}


PRODUCTS = {
    "nötfärs": [product("1", "Nötfärs 12%", 60), product("2", "Nötfärs 5%", 80)],
    "gul lök": [product("3", "Gul Lök Klass 1", 15, 1, "kg")],
}


class FakePrimat:
    def __init__(self):
        self.calls, self.terms, self.error = [], [], None

    def __call__(self, request):
        path, params = request.url.path.removeprefix("/api/v3"), request.url.params
        self.calls.append(path)
        if self.error:
            return httpx.Response(429, json={"error": {"code": self.error, "message": "x"}})
        if path == "/stores":
            return httpx.Response(200, json={"data": STORES})
        if path == "/stores/resolve":
            if params["place"] == "75320":
                return httpx.Response(200, json={"place": {"latitude": 59.8586, "longitude": 17.6389}})
            return httpx.Response(404, json={"error": {"code": "place_not_found", "message": "x"}})
        if path == "/batch":
            body = json.loads(request.content)
            rows = {p["product_id"]: p for found in PRODUCTS.values() for p in found}
            assert body["stores"] == ["willys:1001"] and all(k["chain"] == "willys" for k in body["lookups"])
            found = [[rows[k["product_id"]]] if k["product_id"] in rows else [] for k in body["lookups"]]
            return httpx.Response(200, json={"data": [
                {"lookup": k, "count": len(hits), "results": hits} for k, hits in zip(body["lookups"], found, strict=True)]})
        if path == "/products":
            self.terms.append(params["q"])
            return httpx.Response(200, json={"data": PRODUCTS.get(params["q"], [])})
        return httpx.Response(200, json=PAGES[params.get("cursor")])


def ingredient(name, amount=500, unit="g", allergens=(), pantry=False):
    return {"vara": name, "mangd": amount, "enhet": unit, "mangdtext": f"{amount} {unit}",
            "allergener": list(allergens), "basvara": pantry}


def dish(slot, title, *ingredients, **changes):
    return {"plats": slot, "titel": title, "beskrivning": "Gott.", "minuter": 30, "utrustning": ["ugn"],
            "ingredienser": list(ingredients) or [ingredient("nötfärs"), ingredient("gul lök", 200),
                                                   ingredient("salt", 5, pantry=True)],
            "steg": ["Laga maten.", "Servera."], **changes}


class FakeAi:
    """Svarar som Ollama. Lägg svar i answers för att styra, annars kommer en ny rätt per plats."""

    def __init__(self):
        self.prompts, self.answers = [], []

    def __call__(self, request):
        body = json.loads(request.content)
        self.prompts.append(body["messages"][1]["content"])
        if self.answers:
            dishes = self.answers.pop(0)
        else:
            slots = body["format"]["properties"]["ratter"]["items"]["properties"]["plats"]["enum"]
            dishes = [dish(slot, f"Rätt {len(self.prompts)} {slot}") for slot in slots]
        return httpx.Response(200, json={"message": {"content": json.dumps({"ratter": dishes})}, "done_reason": "stop"})


class FakeHome:
    """Home Assistant: svarar på adresskontrollen och sparar det som webhooken får."""

    def __init__(self):
        self.sent, self.status, self.name = [], 200, "Home Assistant"

    def __call__(self, request):
        if request.url.path == "/manifest.json":
            return httpx.Response(self.status, json={"name": self.name})
        self.sent.append((request.url.path, json.loads(request.content)))
        return httpx.Response(self.status)


@pytest.fixture
def home():
    return FakeHome()


@pytest.fixture
def fake():
    return FakePrimat()


@pytest.fixture
def fake_ai():
    return FakeAi()


@pytest.fixture
def off():
    """Svar från Open Food Facts per streckkod."""
    return {}


@pytest.fixture
def lager(tmp_path):
    return Lager(tmp_path / "test.db")


@pytest.fixture
def app(fake, fake_ai, off, home, lager):
    def food_facts(request):
        code = request.url.path.rsplit("/", 1)[1].removesuffix(".json")
        return httpx.Response(200, json={"product": off[code]}) if code in off else httpx.Response(404)

    return create_app(lager, Primat("nyckel", transport=httpx.MockTransport(fake)),
                      Ai(lager, {"OLLAMA_URL": "http://ollama"}, httpx.MockTransport(fake_ai)),
                      httpx.Client(transport=httpx.MockTransport(food_facts)), off_pause=0,
                      homeassistant=HomeAssistant(lager, httpx.MockTransport(home)),
                      notices=Notiser(lager, httpx.MockTransport(home)))


@pytest.fixture
def visitor(app):
    return TestClient(app)


@pytest.fixture
def client(app):
    """Inloggad administratör som är klar med uppstartsguiden."""
    client = TestClient(app)
    client.post("/start", data={"namn": "Anna", "losenord": PASSWORD, "igen": PASSWORD})
    client.post("/uppstart", data={"gor": "klar"})
    return client


@pytest.fixture
def member(app, client, lager):
    Konton(lager).create("Bo", PASSWORD, "medlem")
    member = TestClient(app)
    member.post("/logga-in", data={"namn": "Bo", "losenord": PASSWORD})
    return member


@pytest.fixture
def family_admin(app, client, lager):
    Konton(lager).create("Cia", PASSWORD, "familjeadmin")
    family_admin = TestClient(app)
    family_admin.post("/logga-in", data={"namn": "Cia", "losenord": PASSWORD})
    return family_admin


def wait(app):
    for _ in range(500):
        if not app.state.jobb.running:
            return app.state.jobb.error
        time.sleep(0.01)
    raise AssertionError("Bakgrundsarbetet blev aldrig klart")
