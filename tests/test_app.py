import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import butiker
from app.main import create_app
from app.primat import Primat
from tests.conftest import offer

FORM = {"adults": "2", "children": "3", "days": "5", "meals": ["lunch", "middag"],
        "equipment": ["ugn", "fritos"], "allergens": ["agg"], "other_allergies": "kiwi, Kiwi , <b>nät</b>"}


def choose(client):
    client.get("/butik?q=75320")
    return client.post("/butik", data={"butik": "willys:1001"})


def test_first_visit_asks_for_store_and_family(client):
    text = client.get("/").text
    assert "Välj butik" in text and "Berätta om familjen" in text


def test_settings_are_saved_and_escaped(client, lager):
    client.post("/installningar", data=FORM)
    text = client.get("/mer").text
    assert "2 vuxna, 3 barn" in text and "Lunch, Middag, 5 dagar" in text
    assert "<b>nät" not in text
    assert lager.get("installningar")[0]["other_allergies"] == ["kiwi", "<b>nät</b>"]
    assert 'value="fritos" checked' in client.get("/installningar").text


@pytest.mark.parametrize("change", [{"meals": []}, {"equipment": ["bastu"]}, {"adults": "0"}, {"days": "8"},
                                    {"children": "x"}, {"other_allergies": "a" * 41}])
def test_invalid_settings_are_refused(client, lager, change):
    response = client.post("/installningar", data={**FORM, **change})
    assert response.status_code == 422 and "Inget sparades" in response.text
    assert lager.get("installningar") == (None, None)


def test_postcode_with_space_finds_stores_in_neighbouring_town(client):
    text = client.get("/butik", params={"q": "753 20"}).text
    assert text.index("Coop Uppsala") < text.index("Willys Sävja")
    assert "Kiruna" not in text and "Lidl" not in text
    assert "Bara erbjudanden" in text


def test_store_name_and_chain_filter(client):
    text = client.get("/butik", params={"q": "sävja", "kedja": "willys"}).text
    assert "Willys Sävja Eken" in text
    assert "Ingen butik hittades" in client.get("/butik", params={"q": "sävja", "kedja": "coop"}).text


def test_offers_show_current_food_only_and_are_fetched_once_a_day(client, fake):
    choose(client)
    text = client.get("/erbjudanden").text
    assert "Falukorv" in text and "Blandfärs" in text and "Okänd vara" in text
    assert "Schampo" not in text and "Gammal ost" not in text
    assert "20:50 kr" in text and "primat.nu" in text
    client.get("/erbjudanden")
    assert fake.calls.count("/prices") == 2


def test_old_offers_are_shown_when_quota_is_spent(client, fake, lager):
    choose(client)
    client.get("/erbjudanden")
    with lager.db() as db:
        db.execute("UPDATE data SET sparad = '2020-01-01T00:00:00+00:00'")
    fake.error = "daily_row_budget_exceeded"
    text = client.get("/erbjudanden").text
    assert "gratiskvot" in text and "Falukorv" in text


def test_unknown_store_is_refused(client, lager):
    assert client.post("/butik", data={"butik": "willys:999"}).status_code == 422
    assert lager.get("butik") == (None, None)


def test_missing_key_is_explained(lager):
    client = TestClient(create_app(lager, Primat("")))
    client.post("/start", data={"namn": "Anna", "losenord": "hemligt-ord", "igen": "hemligt-ord"})
    assert "Mer, Nycklar" in client.get("/butik?q=Sävja").text


def test_posts_from_other_sites_are_refused(client):
    assert client.post("/installningar", data=FORM, headers={"Origin": "https://ond.example"}).status_code == 403
    assert client.post("/installningar", data=FORM, headers={"Origin": "http://testserver"}).status_code == 200


def test_raw_ingredients_come_first():
    rows = [offer("a", "Skafferi"), offer("b", "Skafferi"), offer("c", "Frukt & Grönt"), offer("d", "Kött, chark")]
    assert list(butiker.group_offers(rows)) == ["Kött, chark", "Frukt & Grönt", "Skafferi"]


def test_distance():
    assert 6 < butiker.distance_km((59.8586, 17.6389), (59.8041, 17.6735)) < 7


def test_seafood_is_food_but_pet_food_is_not():
    assert butiker.is_food(offer("Lax", "Fisk & Skaldjur > Fisk"))
    assert not butiker.is_food(offer("Hundben", "Djur > Hund"))


def test_a_web_page_instead_of_prices_is_explained(client, lager):
    """Primat kan svara med en sida om underhåll, och statusen 200."""
    page = httpx.MockTransport(lambda _request: httpx.Response(200, text="<html>Underhåll</html>"))
    other = TestClient(create_app(lager, Primat("nyckel", transport=page)), cookies=client.cookies)
    response = other.get("/butik?q=Uppsala")
    assert response.status_code == 200 and "Primat svarade med ett fel (200)" in response.text


def test_the_amount_at_home_can_be_filled_in_without_a_store(client, lager):
    client.post("/skafferi/alltid", data={"vara": "Pasta", "minst": "500", "enhet": "g"})
    found, = lager.shopping()
    assert client.post(f"/inkop/{found['id']}/hemma", data={"mangd": "100"}).status_code == 200
    assert lager.shopping()[0]["missing"] == 400


def test_everyone_can_put_the_app_on_the_home_screen(client, member):
    for who in (client, member):
        text = who.get("/mer").text
        assert 'id="hemskarm"' in text and "Välj Lägg till på startskärmen" in text and "/static/hemskarm.js" in text


def test_the_phone_gets_its_icons_without_logging_in(app):
    visitor = TestClient(app)
    manifest = json.loads(visitor.get("/static/manifest.webmanifest").text)
    assert {"192x192", "512x512"} <= {icon["sizes"] for icon in manifest["icons"]} and manifest["display"] == "standalone"
    for path in ("/static/ikon-apple.png", *(icon["src"] for icon in manifest["icons"])):
        assert visitor.get(path).status_code == 200, path
