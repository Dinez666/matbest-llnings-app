"""Matlådor, skafferiet och förslagen att köpa extra på kampanj."""

from datetime import timedelta

import pytest

from app import inkop, planering
from app.skafferi import Skafferi, identify, is_durable
from tests.conftest import LATER, PRODUCTS, START, dish, ingredient, product, wait
from tests.test_mat import plan, prepare


@pytest.fixture
def pasta(monkeypatch):
    monkeypatch.setitem(PRODUCTS, "spaghetti", [product("9", "Spaghetti", 20)])
    monkeypatch.setitem(PRODUCTS, "penne", [product("8", "Pasta Penne", 20)])
    monkeypatch.setitem(PRODUCTS, "salt", [product("7", "Salt", 10, 1, "kg")])


def week(client, app, fake_ai, *ingredients):
    """Planerar och godkänner en vecka där första rätten har ingredienserna."""
    fake_ai.answers = [[dish("1-middag", f"Rätt {len(fake_ai.prompts)}", *ingredients),
                        dish("2-middag", f"Annat {len(fake_ai.prompts)}", ingredient("gul lök"))]]
    assert plan(client, app) == ""
    client.post("/veckoplan/godkann")
    assert wait(app) == ""


def item(lager, name):
    return next(i for i in lager.shopping() if i["name"] == name)


@pytest.mark.parametrize("name, key", [
    ("spaghetti", "pasta"), ("Fullkornspasta", "pasta"), ("olivolja", "olja"), ("svartpeppar", "peppar"),
    ("jasminris", "ris"), ("torkad oregano", "oregano")])
def test_same_staple_with_other_words(name, key):
    assert identify(name)[0] == key


@pytest.mark.parametrize("name", ["glutenfri pasta", "färsk pasta", "gris", "tomatpuré", "vitlök", "paprika", "tonfisk i olja",
                                  "soltorkade tomater i olja", "tun i olie", "sill i senap", "äppelmos utan socker"])
def test_different_things_are_kept_apart(name):
    assert identify(name)[0] not in {"pasta", "ris", "peppar", "olja", "senap", "socker"}


def test_tuna_in_oil_is_bought_even_with_oil_at_home(client, app, lager, fake_ai, monkeypatch):
    monkeypatch.setitem(PRODUCTS, "tonfisk i olja", [product("77", "Tonfisk i olja", 20, 185)])
    prepare(client)
    client.post("/skafferi", data={"vara": "Olja"})
    week(client, app, fake_ai, ingredient("tonfisk i olja", 185), ingredient("olja till stekning", 20, "ml"))
    tuna = item(lager, "tonfisk i olja")
    assert not tuna["home"] and tuna["products"][0]["name"] == "Tonfisk i olja" and item(lager, "olja till stekning")["home"]


def test_only_dry_goods_are_durable():
    assert is_durable("spaghetti") and is_durable("röda linser") and is_durable("vetemjöl")
    assert not any(map(is_durable, ["färsk pasta", "nötfärs", "mjölk", "gröna bönor", "potatis"]))


@pytest.mark.parametrize("text, factor, result", [
    ("3 dl", 1.5, "4,5 dl"), ("1/2 tsk", 2, "1 tsk"), ("1 ½ msk", 2, "3 msk"), ("1-2 lökar", 2, "2-4 lökar"),
    ("2 burkar à 400 g", 1.5, "3 burkar à 400 g"), ("400 g (1 burk)", 1.5, "600 g"), ("en nypa", 2, "en nypa"),
    ("0,5 dl", 0.5, "0,25 dl")])
def test_amounts_are_scaled(text, factor, result):
    assert planering.scale_text(text, factor) == result


def test_lunchboxes_add_portions(client, app, lager, fake_ai):
    prepare(client, meals=["lunch", "middag"])
    assert plan(client, app, matlador="2", lada=[str(START), str(START + timedelta(days=1))]) == ""
    boxes = {d["plats"]: (d["portioner"], d["matlador"]) for d in lager.value("plan")["ratter"]}
    assert boxes == {"1-lunch": (3, 0), "1-middag": (5, 2), "2-lunch": (3, 0), "2-middag": (5, 2)}
    assert "1-middag: 5" in fake_ai.prompts[0] and "räcka till matlådor" in fake_ai.prompts[0]
    client.post("/ratt/1-middag/byt")
    wait(app)
    assert "1-middag: 5" in fake_ai.prompts[-1]
    assert "2 matlådor" in client.get("/").text and "varav 2 till matlådor" in client.get("/ratt/1-middag").text


def test_lunchboxes_can_change_per_dish(client, member, app, lager):
    prepare(client)
    plan(client, app)
    lager.set("plan", {**lager.value("plan"), "godkand": True})
    before = lager.value("plan")["ratter"][0]
    client.post("/ratt/1-middag/matlador", data={"antal": "3"})
    after = lager.value("plan")["ratter"][0]
    assert after["portioner"] == 6 and after["ingredienser"][0]["mangd"] == 1000
    assert after["ingredienser"][0]["mangdtext"] == "1000 g" and not lager.value("plan")["godkand"]
    client.post("/ratt/1-middag/matlador", data={"antal": "0"})
    assert lager.value("plan")["ratter"][0]["ingredienser"] == before["ingredienser"]
    assert client.post("/ratt/1-middag/matlador", data={"antal": "13"}).status_code == 422


def test_staple_at_home_is_not_bought_until_empty(client, member, app, lager, fake, fake_ai, pasta):
    prepare(client)
    member.post("/skafferi", data={"vara": ["Pasta", ""]})
    week(client, app, fake_ai, ingredient("spaghetti"))
    assert "Pasta" in fake_ai.prompts[0] and item(lager, "spaghetti")["home"] and "spaghetti" not in fake.terms
    spaghetti = item(lager, "spaghetti")
    member.post(f"/inkop/{spaghetti['id']}/hemma", data={"finns": "0"})
    assert item(lager, "spaghetti")["products"][0]["name"] == "Spaghetti" and not Skafferi(lager).all()
    member.post(f"/inkop/{spaghetti['id']}/hemma", data={"finns": "1"})
    assert item(lager, "spaghetti")["home"] and Skafferi(lager).all()[0]["namn"] == "Pasta"


def test_leftovers_last_until_they_are_used(client, app, lager, fake_ai, pasta):
    """Tre paket à 500 g räcker till tre veckor med 500 g, även med en annan sorts pasta."""
    prepare(client)
    week(client, app, fake_ai, ingredient("spaghetti"))
    bought = item(lager, "spaghetti")
    lager.update_shopping(bought["id"], {"products": [{**bought["products"][0], "count": 3}]})
    for tick in ("1", "1", "0", "1"):
        client.post(f"/inkop/{bought['id']}/klar", data={"klar": tick})
    assert Skafferi(lager).all()[0]["mangd"] == 1500 and Skafferi(lager).all()[0]["kvar"] == 1000
    for on in ("0", "1", "1"):
        client.post("/inkop/alla-klara", data={"vara": bought["id"], "klar": on})
    assert Skafferi(lager).all()[0]["mangd"] == 1500
    client.post("/veckoplan/godkann")  # Samma vecka igen drar inte av två gånger.
    wait(app)
    assert item(lager, "spaghetti")["home"] and Skafferi(lager).all()[0]["mangd"] == 1500
    week(client, app, fake_ai, ingredient("penne"))
    assert item(lager, "penne")["home"] and Skafferi(lager).all()[0]["kvar"] == 500
    assert "Ni har ungefär 1 kg. Veckan behöver 500 g." in client.get("/skafferi").text
    week(client, app, fake_ai, ingredient("penne"))
    assert item(lager, "penne")["home"] and "Ni har ungefär 500 g. Veckan" in client.get("/skafferi").text
    week(client, app, fake_ai, ingredient("penne"))
    assert not item(lager, "penne")["home"] and item(lager, "penne")["products"]


def test_spice_is_asked_for_once(client, app, lager, fake_ai, pasta):
    prepare(client)
    week(client, app, fake_ai, ingredient("salt", 5, pantry=True))
    text = client.get("/inkop").text
    assert "Har ni det här hemma?" in text
    client.post(f"/inkop/{item(lager, 'salt')['id']}/hemma", data={"finns": "1"})
    week(client, app, fake_ai, ingredient("salt", 5, pantry=True))
    text = client.get("/inkop").text
    assert "Har ni det här hemma?" not in text and "Finns hemma" in text


def test_extra_is_suggested_on_campaign(client, app, lager, fake_ai, pasta, monkeypatch):
    campaign = {"price": 12, "label": "12,00/st, Max 4 köp", "valid_until": LATER}
    monkeypatch.setitem(PRODUCTS, "spaghetti", [product("9", "Spaghetti", 20, member=12, offer=campaign)])
    prepare(client)
    week(client, app, fake_ai, ingredient("spaghetti"), ingredient("nötfärs"))
    spaghetti = item(lager, "spaghetti")
    assert spaghetti["products"][0]["stock"] == {"count": 3, "price": 36}
    assert "Köp 3" in client.get("/inkop").text and not item(lager, "nötfärs")["products"][0]["stock"]
    client.post(f"/inkop/{spaghetti['id']}/extra")
    assert item(lager, "spaghetti")["products"][0]["count"] == 3 and "Köp bara 1" in client.get("/inkop").text
    client.post(f"/inkop/{spaghetti['id']}/klar", data={"klar": "1"})
    assert Skafferi(lager).all()[0]["mangd"] == 1500


def test_campaign_limit_and_ordinary_price():
    row = product("9", "Spaghetti", 12)
    assert inkop.purchase(row, 500, "g")["stock"] is None
    assert inkop.purchase({**row, "campaign": "Max 2 köp"}, 500, "g")["stock"]["count"] == 2
    assert inkop.purchase({**row, "campaign": "Max 1 köp"}, 500, "g")["stock"] is None


def test_fresh_food_cannot_be_put_in_the_pantry(client, app, lager):
    prepare(client)
    plan(client, app)
    client.post("/veckoplan/godkann")
    wait(app)
    assert client.post(f"/inkop/{item(lager, 'nötfärs')['id']}/hemma", data={"finns": "1"}).status_code == 422


@pytest.fixture
def tomatoes(monkeypatch):
    monkeypatch.setitem(PRODUCTS, "krossade tomater", [product("6", "Krossade Tomater", 10, 200)])


def test_only_the_missing_amount_is_bought(client, member, app, lager, fake_ai, tomatoes):
    """Receptet kräver 800 g och 200 g finns hemma."""
    prepare(client)
    member.post("/skafferi", data={"vara": "Krossade tomater"})
    member.post("/skafferi/mangd", data={"nyckel": "krossade tomater", "mangd": "200", "enhet": "g"})
    week(client, app, fake_ai, ingredient("krossade tomater", 800))
    found = item(lager, "krossade tomater")
    assert (found["home"], found["have"], found["missing"], found["products"][0]["count"]) == (False, 200, 600, 3)
    assert "Ni har ungefär 200 g. Det saknas 600 g." in member.get("/inkop").text
    assert "Veckan behöver 800 g, så det saknas 600 g" in member.get("/skafferi").text
    member.post(f"/inkop/{found['id']}/klar", data={"klar": "1"})
    assert Skafferi(lager).all()[0]["mangd"] == 800 and Skafferi(lager).all()[0]["kvar"] == 0


def test_amount_can_be_filled_in_on_the_list(client, member, app, lager, fake_ai, tomatoes):
    prepare(client)
    member.post("/skafferi", data={"vara": "Krossade tomater"})
    week(client, app, fake_ai, ingredient("krossade tomater", 400))
    path = f"/inkop/{item(lager, 'krossade tomater')['id']}/hemma"
    assert "Behöver 400 g. Kontrollera att det räcker." in member.get("/inkop").text
    member.post(path, data={"mangd": "150,5"})
    assert item(lager, "krossade tomater")["products"][0]["count"] == 2
    member.post(path, data={"mangd": "1 000"})
    assert item(lager, "krossade tomater")["home"] and "ni har ungefär 1 kg" in member.get("/inkop").text
    member.post(path, data={"mangd": "0"})
    assert item(lager, "krossade tomater")["missing"] == 400 and not Skafferi(lager).all()
    assert member.post(path, data={"mangd": "mycket"}).status_code == 422


def test_two_kinds_share_what_is_at_home(client, app, lager, fake_ai, pasta):
    prepare(client)
    week(client, app, fake_ai, ingredient("spaghetti"), ingredient("penne"))
    for name, amount in (("spaghetti", "500"), ("penne", "700")):
        client.post(f"/inkop/{item(lager, name)['id']}/hemma", data={"mangd": amount})
    assert item(lager, "spaghetti")["home"] and item(lager, "penne")["missing"] == 300
