"""Kyl och frys, laga-läget, det som alltid ska finnas hemma, sparade listor, matkostnad och streckkoder."""

import json
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import inkop
from app.ai import Ai
from app.lager import Lager
from app.main import create_app
from app.mealie import Mealie, minutes
from app.primat import Primat
from app.sidor.gemensamt import field
from app.skafferi import Skafferi
from tests.conftest import PRODUCTS, START, TODAY, dish, ingredient, product, wait
from tests.test_kopplingar import FakeMealie
from tests.test_mat import plan, prepare
from tests.test_skafferi import item, week


@pytest.fixture
def pantry(lager):
    return Skafferi(lager)


def put(client, name, amount="", unit="g", place="kyl", date="", **extra):
    return client.post("/skafferi/ny", data={"vara": name, "mangd": amount, "enhet": unit, "plats": place, "datum": str(date),
                                             **extra})


def left(pantry, key):
    return {row["nyckel"]: (row["mangd"], row["kvar"]) for row in pantry.all() if row["nyckel"].split("|")[0] == key}


# Kyl, frys och bäst före

def test_an_old_pantry_gets_places(tmp_path):
    path = tmp_path / "gammal.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE skafferi (nyckel TEXT PRIMARY KEY, namn TEXT NOT NULL, mangd REAL, enhet TEXT)")
        db.execute("INSERT INTO skafferi VALUES ('pasta', 'Pasta', 500, 'g')")
    for _start in range(2):
        row = Skafferi(Lager(path)).all()[0]
        assert (row["plats"], row["bast_fore"], row["kvar"]) == ("skafferi", None, 500)


def test_the_ai_is_told_what_to_eat_first(client, app, fake_ai):
    prepare(client)
    put(client, "kycklingfilé", "600", date=START + timedelta(days=2))
    put(client, "gammal lax", "400", date=TODAY - timedelta(days=1))
    put(client, "torsk", "500", place="frys")
    put(client, "grädde")
    week(client, app, fake_ai, ingredient("nötfärs"))
    prompt = fake_ai.prompts[0]
    assert "Kycklingfilé 600 g (senast dag 3), Grädde" in prompt and "frysen och får gärna användas: Torsk 500 g" in prompt
    assert "lax" not in prompt.lower()


def test_fresh_food_at_home_is_not_bought_again(client, app, lager, fake_ai, pantry):
    prepare(client)
    put(client, "nötfärs", "400", date=START + timedelta(days=1))
    week(client, app, fake_ai, ingredient("nötfärs", 900))
    beef = item(lager, "nötfärs")
    assert (beef["have"], beef["missing"], beef["products"][0]["count"]) == (400, 500, 1)
    client.post(f"/inkop/{beef['id']}/klar", data={"klar": "1"})
    assert left(pantry, "nötfärs") == {"nötfärs|kyl": (900, 0)}


def test_outdated_food_in_the_fridge_does_not_count(client, app, lager, fake_ai):
    prepare(client)
    put(client, "nötfärs", "500", date=TODAY - timedelta(days=1))
    week(client, app, fake_ai, ingredient("nötfärs"))
    assert not item(lager, "nötfärs").get("have")
    assert "Datumet har gått ut" in client.get("/skafferi").text and "Ät upp först: Nötfärs" in client.get("/").text


def test_the_fridge_is_used_before_the_freezer(client, app, fake_ai, pantry):
    prepare(client)
    put(client, "nötfärs", "300", place="frys")
    put(client, "nötfärs", "300", date=START)
    week(client, app, fake_ai, ingredient("nötfärs", 400))
    assert left(pantry, "nötfärs") == {"nötfärs|kyl": (300, 0), "nötfärs|frys": (300, 200)}
    week(client, app, fake_ai, ingredient("lax"))
    assert left(pantry, "nötfärs") == {"nötfärs|frys": (200, 200)}


def test_an_answer_on_the_list_keeps_the_fridge_and_the_freezer_apart(client, app, lager, fake_ai, pantry):
    """Svaret gäller allt som finns hemma. Det som skiljer tas från kylen, för den används först."""
    prepare(client)
    put(client, "nötfärs", "500", place="frys")
    put(client, "nötfärs", "200", date=START)
    week(client, app, fake_ai, ingredient("nötfärs", 1500))
    frozen, chilled = ("nötfärs|frys", 500), ("nötfärs|kyl", 200)
    for answer, rows in (("700", {frozen, chilled}), ("650", {frozen, ("nötfärs|kyl", 150)}),
                         ("800", {frozen, ("nötfärs|kyl", 300)}), ("400", {("nötfärs|frys", 400)}),
                         ("600", {("nötfärs|frys", 600)})):
        client.post(f"/inkop/{item(lager, 'nötfärs')['id']}/hemma", data={"mangd": answer})
        assert {(row["nyckel"], row["mangd"]) for row in pantry.all()} == rows
        assert item(lager, "nötfärs")["missing"] == 1500 - int(answer)
    row, = pantry.all()
    assert row["bast_fore"] == str(TODAY + timedelta(days=90))


def test_new_food_replaces_what_is_out_of_date(client, app, lager, fake_ai, pantry):
    """Annars läggs den nya färsen ihop med den gamla, och då räknas även den som utgången."""
    prepare(client)
    put(client, "nötfärs", "500", date=TODAY - timedelta(days=2))
    put(client, "nötfärs", "800", date=TODAY + timedelta(days=9))
    row, = pantry.all()
    assert (row["mangd"], row["bast_fore"]) == (800, str(TODAY + timedelta(days=9)))
    week(client, app, fake_ai, ingredient("nötfärs"))
    assert item(lager, "nötfärs")["home"]
    put(client, "nötfärs", "100", date=TODAY + timedelta(days=5))  # Det som inte har gått ut läggs ihop som förut.
    row, = pantry.all()
    assert (row["mangd"], row["bast_fore"]) == (900, str(TODAY + timedelta(days=5)))


def test_what_is_bought_is_kept_apart_from_what_is_out_of_date(client, app, lager, fake_ai, pantry, monkeypatch):
    """Den gamla ketchupen står kvar i kylen tills någon säger att den är slängd. Den nya räknas som hemma."""
    monkeypatch.setitem(PRODUCTS, "ketchup", [product("12", "Ketchup", 25, 1000)])
    prepare(client)
    put(client, "ketchup", "300", date=TODAY - timedelta(days=1))
    week(client, app, fake_ai, ingredient("ketchup", 200))
    path = f"/inkop/{item(lager, 'ketchup')['id']}"
    for action, data, new in (("klar", {"klar": "1"}, {"ketchup": 1000}), ("klar", {"klar": "0"}, {}),
                              ("hemma", {"mangd": "150"}, {"ketchup": 150}), ("hemma", {"finns": "1"}, {"ketchup": None})):
        client.post(f"{path}/{action}", data=data)
        assert {row["nyckel"]: row["mangd"] for row in pantry.all()} == {"ketchup|kyl": 300, **new}
    client.post("/veckoplan/godkann")
    assert wait(app) == "" and item(lager, "ketchup")["home"]


def test_rows_can_be_moved_and_merged(client, pantry):
    put(client, "nötfärs", "300", place="frys")
    put(client, "nötfärs", "200", date=TODAY)
    form = {"nyckel": "nötfärs|kyl", "mangd": "200", "enhet": "g", "plats": "frys", "datum": str(TODAY)}
    client.post("/skafferi/mangd", data=form)
    row, = pantry.all()
    assert (row["nyckel"], row["mangd"], row["bast_fore"]) == ("nötfärs|frys", 500, str(TODAY + timedelta(days=90)))
    for wrong in ({"plats": "garage"}, {"datum": "i morgon"}, {"enhet": "kg"}):
        assert client.post("/skafferi/mangd", data={**form, "nyckel": "nötfärs|frys", **wrong}).status_code == 422
    assert put(client, " ").status_code == 422


def test_half_a_lemon_is_still_there_after_a_new_date(client, pantry):
    put(client, "citron", "0,5", "st")
    form = re.search(r'action="/skafferi/mangd".*?</form>', client.get("/skafferi").text, re.DOTALL)[0]
    fields = dict(re.findall(r'name="(nyckel|mangd|minst)" value="([^"]*)"', form))
    assert fields["mangd"] == "0,5"
    client.post("/skafferi/mangd", data={**fields, "enhet": "st", "plats": "kyl", "datum": str(TODAY + timedelta(days=9))})
    row, = pantry.all()
    assert (row["mangd"], row["bast_fore"]) == (0.5, str(TODAY + timedelta(days=9)))


@pytest.mark.parametrize("value, text", [
    (0.5, "0,5"), (1.5, "1,5"), (33.333, "33,333"), (499.6, "500"), (2, "2"), (10, "10"), (0, ""), (None, "")])
def test_amounts_in_forms(value, text):
    assert field(value) == text


def test_leftovers_are_asked_about(client, app, lager, fake_ai, pantry):
    prepare(client)
    week(client, app, fake_ai, ingredient("nötfärs", 300))
    path = f"/inkop/{item(lager, 'nötfärs')['id']}/klar"
    client.post(path, data={"klar": "1"})
    (key, rest), = pantry.rests().items()
    assert (rest["namn"], rest["mangd"], rest["plats"]) == ("nötfärs", 200, "kyl") and not pantry.all()
    assert "Blir det här över?" in client.get("/skafferi").text
    assert 'value="nötfärs"' in client.get(f"/skafferi/ny?rest={key}").text
    client.post(path, data={"klar": "0"})
    assert not pantry.rests()
    client.post(path, data={"klar": "1"})
    put(client, "nötfärs", "200", rest=key)
    assert not pantry.rests() and left(pantry, "nötfärs") == {"nötfärs|kyl": (200, 200)}
    # Resten i kylen gör inte att det som redan är köpt måste köpas igen.
    client.post("/veckoplan/godkann")
    assert wait(app) == ""
    beef = item(lager, "nötfärs")
    assert beef["done"] and not beef["staple"] and left(pantry, "nötfärs") == {"nötfärs|kyl": (200, 200)}


# Laga-läget

@pytest.fixture
def pasta(monkeypatch):
    monkeypatch.setitem(PRODUCTS, "spaghetti", [product("9", "Spaghetti", 20)])


def test_cooking_draws_from_the_pantry_once(client, member, app, lager, fake_ai, pantry, pasta):
    prepare(client)
    client.post("/skafferi", data={"vara": "Pasta"})
    client.post("/skafferi/mangd", data={"nyckel": "pasta", "mangd": "1200", "enhet": "g"})
    week(client, app, fake_ai, ingredient("spaghetti"))
    path = f"/maltid/{START}/middag"
    assert f"{path}/laga" in client.get("/ratt/1-middag").text
    assert 'type="checkbox"' in member.get(f"{path}/laga").text and left(pantry, "pasta") == {"pasta": (1200, 700)}
    for _twice in range(2):
        member.post(f"{path}/lagat")
        assert left(pantry, "pasta") == {"pasta": (700, 700)}
    assert "Lagad" in client.get("/").text and "Hur var maten?" in client.get("/").text
    assert client.post("/omdome", data={"titel": lager.value("plan")["ratter"][0]["titel"], "omdome": "gott"}).status_code == 200
    client.post("/veckoplan/godkann")  # Den lagade rätten ska varken handlas eller dras av igen.
    assert wait(app) == ""
    assert not any(i["name"] == "spaghetti" for i in lager.shopping()) and left(pantry, "pasta") == {"pasta": (700, 700)}
    week(client, app, fake_ai, ingredient("lax"))
    assert left(pantry, "pasta") == {"pasta": (700, 700)}


def test_two_taps_at_once_draw_once(client, app, lager, pantry, fake_ai, pasta):
    prepare(client)
    put(client, "spaghetti", "2000", place="skafferi")
    week(client, app, fake_ai, ingredient("spaghetti"))
    t = app.state.tjanster
    entry = next(e for e in t.calendar.entries() if e["datum"] == str(START))
    with ThreadPoolExecutor(8) as pool:
        for round_ in range(5):
            list(pool.map(lambda _tap: t.pantry.cook(entry), range(8)))
            assert left(pantry, "pasta") == {"pasta": (1500, 1500)}, round_
            list(pool.map(lambda _tap: t.pantry.uncook(entry), range(8)))
            assert left(pantry, "pasta") == {"pasta": (2000, 1500)}, round_


def test_cooked_food_does_not_cover_another_dish(client, app, lager, fake_ai):
    prepare(client)
    week(client, app, fake_ai, ingredient("nötfärs", 400))
    client.post(f"/inkop/{item(lager, 'nötfärs')['id']}/klar", data={"klar": "1"})  # Ett paket på 500 g.
    client.post(f"/maltid/{START}/middag/lagat")
    plan = lager.value("plan")
    lager.set("plan", {**plan, "ratter": [*plan["ratter"], dish("2-middag", "Köttgryta", ingredient("nötfärs", 500))]})
    for _twice in range(2):
        client.post("/veckoplan/godkann")
        assert wait(app) == ""
        beef = item(lager, "nötfärs")
        assert not beef["done"] and (beef["have"], beef["missing"]) == (100, 400)
    client.post(f"/inkop/{beef['id']}/klar", data={"klar": "1"})
    client.post("/veckoplan/godkann")
    assert wait(app) == "" and item(lager, "nötfärs")["done"]


def test_cooking_can_be_undone(client, app, fake_ai, pantry, pasta):
    prepare(client)
    put(client, "spaghetti", "500", place="skafferi", date=TODAY + timedelta(days=90))
    week(client, app, fake_ai, ingredient("spaghetti"))
    before = pantry.all()
    client.post(f"/maltid/{START}/middag/lagat")
    assert not pantry.all()
    client.post(f"/maltid/{START}/middag/lagat", data={"klar": "0"})
    assert pantry.all() == before and not pantry.cooked()


def test_only_approved_meals_can_be_cooked(client, app):
    prepare(client)
    plan(client, app)
    assert client.post(f"/maltid/{START}/middag/lagat").status_code == 404
    assert "Laga</a>" not in client.get("/ratt/1-middag").text


def test_a_favorite_can_be_cooked(client, app, lager):
    lager.add_favorite({**dish("1-middag", "Gryta"), "portioner": 4})
    text = client.get("/recept/1/laga").text
    assert "Laga maten." in text and "Lagat" not in text and client.get("/recept/2/laga").status_code == 404


# Alltid hemma

def test_what_should_always_be_home_is_bought(client, member, app, lager, fake_ai, pantry, pasta):
    prepare(client)
    put(client, "spaghetti", "800", place="skafferi")
    member.post("/skafferi/mangd", data={"nyckel": "pasta", "mangd": "800", "enhet": "g", "minst": "600"})
    assert not lager.shopping()
    week(client, app, fake_ai, ingredient("spaghetti"))  # 300 g blir kvar, så det fattas 300 g.
    found = item(lager, "spaghetti")
    assert (found["pantry"], found["always"], found["missing"], found["products"][0]["count"]) == (False, 300, 300, 1)
    assert "Fyller på 300 g" in client.get("/inkop").text
    client.post(f"/inkop/{found['id']}/klar", data={"klar": "1"})
    client.post("/veckoplan/godkann")
    wait(app)
    assert item(lager, "spaghetti")["home"] and left(pantry, "pasta") == {"pasta": (1300, 800)}


def test_it_is_added_as_soon_as_it_runs_out(client, member, app, lager, pantry, pasta, monkeypatch):
    monkeypatch.setitem(PRODUCTS, "pasta", [product("9", "Pasta", 20)])
    prepare(client)
    put(client, "pasta", "500", place="skafferi")
    client.post("/skafferi/mangd", data={"nyckel": "pasta", "mangd": "500", "enhet": "g", "minst": "500"})
    for _twice in range(2):
        member.post("/skafferi/slut", data={"nyckel": "pasta"})
        found, = lager.shopping()
        assert (found["need"], found["products"][0]["name"], found["manual"]) == (500, "Pasta", False)
    assert "Slut just nu." in client.get("/skafferi").text
    client.post(f"/inkop/{found['id']}/klar", data={"klar": "1"})
    assert left(pantry, "pasta") == {"pasta": (500, 500)}
    client.post("/skafferi/alltid", data={"vara": "Pasta", "minst": "", "enhet": "g"})
    assert not pantry.minimum()


def test_both_the_week_and_the_minimum_are_bought(client, app, lager, fake_ai, pasta):
    prepare(client)
    client.post("/skafferi/alltid", data={"vara": "spaghetti", "minst": "500", "enhet": "g"})
    week(client, app, fake_ai, ingredient("spaghetti"))
    found = item(lager, "spaghetti")
    assert (found["missing"], found["products"][0]["count"]) == (1000, 2)
    assert len([i for i in lager.shopping() if "pa" in i["name"].lower()]) == 1


@pytest.fixture
def coffee(client, lager, monkeypatch):
    """Det ska alltid finnas minst 1 kg kaffe hemma. Det finns 400 g, och ingen rätt använder det."""
    monkeypatch.setitem(PRODUCTS, "kaffe", [product("50", "Kaffe", 50, 100)])
    prepare(client)
    put(client, "kaffe", "400", place="skafferi")
    client.post("/skafferi/alltid", data={"vara": "kaffe", "minst": "1000", "enhet": "g"})

    def answer(**data):
        """Svarar på frågan på inköpslistan. Returnerar hur många gram och paket som ska köpas."""
        if data:
            client.post(f"/inkop/{item(lager, 'Kaffe')['id']}/hemma", data=data)
        row, = lager.shopping()
        return (0, 0) if row["home"] else (row["missing"], row["products"][0]["count"])
    return answer


def test_an_answer_about_the_amount_fills_up_to_the_minimum(coffee, client):
    assert coffee() == (600, 6)
    for amount, buy in (("400", (600, 6)), ("600", (400, 4)), ("150", (850, 9)), ("0", (1000, 10)), ("1000", (0, 0)),
                        ("300", (700, 7))):
        assert coffee(mangd=amount) == buy, amount
    assert coffee(finns="1") == (0, 0)  # Mängden är okänd, så det räknas som att det räcker.
    assert coffee(finns="0") == (1000, 10)
    client.post("/skafferi/alltid", data={"vara": "kaffe", "minst": "1500", "enhet": "g"})
    assert coffee() == (1500, 15)


def test_an_answer_covers_both_the_week_and_the_minimum(client, app, lager, fake_ai, pantry, monkeypatch):
    """Veckan behöver 200 g och 1 kg ska vara kvar. Med 700 g hemma fattas 500 g."""
    monkeypatch.setitem(PRODUCTS, "spaghetti", [product("9", "Spaghetti", 20, 100)])
    prepare(client)
    client.post("/skafferi/alltid", data={"vara": "spaghetti", "minst": "1000", "enhet": "g"})
    week(client, app, fake_ai, ingredient("spaghetti", 200))
    for amount, missing in (("", 1200), ("700", 500), ("100", 1100), ("0", 1200)):
        if amount:
            client.post(f"/inkop/{item(lager, 'spaghetti')['id']}/hemma", data={"mangd": amount})
        row = item(lager, "spaghetti")
        assert (row["missing"], row["products"][0]["count"]) == (missing, missing / 100) and len(lager.shopping()) == 2
    client.post(f"/inkop/{row['id']}/klar", data={"klar": "1"})
    assert left(pantry, "pasta") == {"pasta": (1200, 1000)}


def test_a_higher_minimum_changes_what_is_already_on_the_list(client, app, lager, fake_ai, pasta):
    prepare(client)
    week(client, app, fake_ai, ingredient("spaghetti", 200))
    client.post("/skafferi/alltid", data={"vara": "spaghetti", "minst": "2000", "enhet": "g"})
    row = item(lager, "spaghetti")
    assert (row["missing"], row["products"][0]["count"]) == (2200, 5) and len(lager.shopping()) == 2


def test_when_it_runs_out_both_the_week_and_the_minimum_are_bought(client, app, lager, fake_ai, pasta):
    """Veckan behöver 300 g och 500 g ska vara kvar. Det räcker med 1 kg hemma, tills någon säger att det är slut."""
    prepare(client)
    put(client, "spaghetti", "1000", place="skafferi")
    client.post("/skafferi/alltid", data={"vara": "spaghetti", "minst": "500", "enhet": "g"})
    week(client, app, fake_ai, ingredient("spaghetti", 300))
    assert item(lager, "spaghetti")["home"]
    client.post("/skafferi/slut", data={"nyckel": "pasta"})
    row = item(lager, "spaghetti")
    assert not row["home"] and (row["missing"], row["always"], row["products"][0]["count"]) == (800, 500, 2)


def test_fresh_food_can_always_be_at_home(client, app, lager, fake_ai, pantry, monkeypatch):
    """Mjölken som veckan använder dras av. Annars tror appen att den finns kvar och köper för lite veckan efter."""
    monkeypatch.setitem(PRODUCTS, "mellanmjölk", [product("70", "Mellanmjölk", 18, 1000, "ml")])
    prepare(client)
    client.post("/skafferi/alltid", data={"vara": "mjölk", "minst": "1000", "enhet": "ml"})
    for bought, after in ((3, 1500), (1, 1000)):  # 1,5 l till veckan och 1 l kvar. Veckan efter finns 1,5 l.
        week(client, app, fake_ai, ingredient("mjölk", 1500, "ml"))
        milk = item(lager, "mjölk")
        assert milk["products"][0]["count"] == bought
        client.post(f"/inkop/{milk['id']}/klar", data={"klar": "1"})
        client.post(f"/maltid/{START}/middag/lagat")
        assert left(pantry, "mjölk") == {"mjölk": (after, after)}


# Olika enheter

def test_grams_and_millilitres_of_the_same_food_are_one_row(client, app, lager, fake_ai, pantry, monkeypatch):
    monkeypatch.setitem(PRODUCTS, "honung", [product("60", "Honung", 40, 500)])
    prepare(client)
    week(client, app, fake_ai, ingredient("honung", 20), ingredient("honung", 15, "ml"))
    row, = (i for i in lager.shopping() if i["name"] == "honung")
    assert (row["need"], row["products"][0]["count"]) == (35, 1)
    client.post(f"/inkop/{row['id']}/klar", data={"klar": "1"})
    assert left(pantry, "honung") == {"honung": (500, 465)}
    week(client, app, fake_ai, ingredient("honung", 400, "ml"))
    assert item(lager, "honung")["home"] and left(pantry, "honung") == {"honung": (465, 65)}
    client.post(f"/maltid/{START}/middag/lagat")
    assert left(pantry, "honung") == {"honung": (65, 65)}


def test_broth_in_millilitres_does_not_use_up_the_cubes(client, app, lager, fake_ai, pantry, monkeypatch):
    """Tärningar i st och färdig buljong i ml är samma slags vara, men 500 ml är inte 500 tärningar."""
    monkeypatch.setitem(PRODUCTS, "buljongtärning", [product("61", "Buljongtärning", 20, 12, "st")])
    monkeypatch.setitem(PRODUCTS, "hönsbuljong", [product("62", "Hönsbuljong", 30, 500, "ml")])
    prepare(client)
    week(client, app, fake_ai, ingredient("buljongtärning", 1, "st"), ingredient("hönsbuljong", 500, "ml"))
    client.post(f"/inkop/{item(lager, 'buljongtärning')['id']}/klar", data={"klar": "1"})
    week(client, app, fake_ai, ingredient("lax"))
    assert left(pantry, "buljong") == {"buljong": (11, 11)}


# Sparade listor

def test_saved_lists(client, member, lager):
    member.post("/listor", data={"namn": "Frukost", "varor": "Mjölk\n  fil \n\nMjölk\n<b>"})
    (key, saved), = lager.value("listor").items()
    assert saved["varor"] == ["Mjölk", "fil", "<b>"] and "<b>" not in member.get("/listor").text.replace("&lt;b&gt;", "")
    lager.add_shopping("mjölk")
    for _twice in range(2):
        assert member.post(f"/listor/{key}/handla").url.path == "/inkop"
        assert [i["name"] for i in lager.shopping()] == ["mjölk", "fil", "<b>"]
    member.post("/listor", data={"lista": key, "namn": "Helg", "varor": "Fil"})
    assert lager.value("listor") == {key: {"namn": "Helg", "varor": ["Fil"]}}
    assert member.post("/listor", data={"namn": "", "varor": "x"}).status_code == 422
    assert member.post("/listor", data={"lista": "fel", "namn": "A", "varor": "x"}).status_code == 404
    member.post(f"/listor/{key}/ta-bort")
    assert not lager.value("listor") and member.post(f"/listor/{key}/handla").status_code == 404


# Matkostnad

def test_cost_per_dish_is_its_share_of_the_packages(client, app, lager, fake_ai):
    prepare(client)
    fake_ai.answers = [[dish("1-middag", "A", ingredient("nötfärs", 250)), dish("2-middag", "B", ingredient("nötfärs", 250))]]
    plan(client, app)
    assert "ca " not in client.get("/").text
    client.post("/veckoplan/godkann")
    wait(app)
    assert inkop.dish_costs(lager.value("plan")["ratter"], lager.shopping()) == {"1-middag": 30, "2-middag": 30}
    assert "ca 30 kr" in client.get("/").text and "Ungefär 30 kr, eller 10 kr per portion" in client.get("/ratt/1-middag").text


def test_purchases_add_up(client, member, app, lager, fake_ai):
    prepare(client)
    week(client, app, fake_ai, ingredient("nötfärs"))
    path = f"/inkop/{item(lager, 'nötfärs')['id']}/klar"
    version = client.get("/inkop/klara").json()["version"]
    for tick in ("1", "1", "0", "1"):
        client.post(path, data={"klar": tick})
    assert [(p["vara"], p["pris"]) for p in lager.purchases()] == [("Nötfärs 12%", 60)]
    assert client.get("/inkop/klara").json()["version"] == version  # Andras mobiler ska inte ladda om för en bock.
    client.post("/veckoplan/godkann")
    wait(app)
    client.post(f"/inkop/{item(lager, 'nötfärs')['id']}/klar", data={"klar": "0"})
    assert not lager.purchases()  # Även efter ett nytt godkännande hör köpet till varan.
    member.post("/kostnad", data={"vara": "Bröd", "pris": "35,50", "datum": str(TODAY)})
    assert "35:50 kr" in member.get("/kostnad").text and "Ungefär 36 kr" in member.get("/kostnad").text
    assert member.post("/kostnad", data={"vara": "Bröd", "pris": "", "datum": str(TODAY)}).status_code == 422
    assert member.post("/kostnad", data={"vara": "B", "pris": "1", "datum": str(TODAY + timedelta(days=1))}).status_code == 422
    member.post(f"/kostnad/{lager.purchases()[0]['id']}/ta-bort")
    assert not lager.purchases() and client.get("/kostnad?manad=fel").status_code == 200


# Streckkoder

def test_barcode_from_the_shop_and_from_the_family(client, app, fake_ai, pantry, monkeypatch):
    monkeypatch.setitem(PRODUCTS, "nötfärs", [{**product("1", "Nötfärs 12%", 60, 0.5, "kg"), "gtin": "07300000000015"}])
    prepare(client)
    week(client, app, fake_ai, ingredient("nötfärs"))
    text = client.get("/skafferi/ny?kod=7300000000015").text
    assert 'value="Nötfärs 12%"' in text and 'value="500"' in text
    put(client, "nötfärs", "500", place="frys", kod="7300000000015")
    text = client.get("/skafferi/ny?kod=7300000000015").text
    assert 'value="nötfärs"' in text and 'value="frys" checked' in text


def test_barcode_from_open_food_facts(client, off):
    off["7311111111116"] = {"product_name": "Kidney beans", "product_name_sv": "Kidneybönor", "product_quantity": "380",
                            "product_quantity_unit": "g"}
    text = client.get("/skafferi/ny?kod=7311111111116").text
    assert 'value="Kidneybönor"' in text and 'value="380"' in text
    assert "inte känd" in client.get("/skafferi/ny?kod=7322222222227").text
    assert client.get("/skafferi/ny?kod=hej").status_code == 422
    assert put(client, "x", kod="hej").status_code == 422


# Recept från Mealie

OWN = {"id": "egen-id", "slug": "mormors-gryta", "name": "Mormors gryta", "description": "Från <b>mormor</b>",
       "recipeServings": 6, "totalTime": "1 timme 20 minuter",
       "recipeIngredient": [{"display": "1 kg nötfärs"}, {"display": "", "note": "2 lökar"}],
       "recipeInstructions": [{"text": "Bryn färsen."}, {"text": "Koka."}]}


@pytest.fixture
def server():
    server = FakeMealie()
    server.own = {"mormors-gryta": OWN, "tom": {"id": "tom", "slug": "tom", "name": "Tom", "recipeIngredient": []}}
    return server


@pytest.fixture
def linked(client, lager, server, fake, fake_ai):
    """En inloggad administratör i en app som är kopplad till Mealie."""
    other = create_app(lager, Primat("nyckel", transport=httpx.MockTransport(fake)),
                       Ai(lager, {"OLLAMA_URL": "http://ollama"}, httpx.MockTransport(answer(fake_ai))), off_pause=0,
                       mealie=Mealie(lager, "http://mealie", "nyckel", httpx.MockTransport(server)))
    admin = TestClient(other, cookies=client.cookies)
    prepare(admin)
    return admin, other


def answer(fake_ai):
    """AI:n som läser recept svarar under recept i stället för ratter."""
    def respond(request):
        body = json.loads(request.content)
        if "recept" not in body["format"]["properties"]:
            return fake_ai(request)
        fake_ai.prompts.append(body["messages"][1]["content"])
        slot, = body["format"]["properties"]["recept"]["items"]["properties"]["plats"]["enum"]
        parts = [{"rad": 1, **ingredient("nötfärs", 500)}, {"rad": 2, **ingredient("gul lök", 100)}]
        found = {"recept": [{"plats": slot, "minuter": 80, "utrustning": ["ugn"], "ingredienser": parts}]}
        return httpx.Response(200, json={"message": {"content": json.dumps(found)}, "done_reason": "stop"})
    return respond


def test_own_recipe_starts_a_plan(linked, lager, fake_ai, server):
    client, app = linked
    assert "Mormors gryta" in client.get("/recept/mealie?q=mormor").text
    assert "1 kg nötfärs" in client.get("/recept/mealie/mormors-gryta").text
    day = TODAY + timedelta(days=2)
    client.post("/recept/mealie/mormors-gryta", data={"till": f"{day}/middag"})
    assert wait(app) == ""
    made = lager.value("plan")
    gryta, = made["ratter"]
    assert (made["start"], gryta["plats"], gryta["portioner"], gryta["minuter"]) == (str(day), "1-middag", 3, 80)
    assert "Skrivet för 6 portioner, räkna om till 3" in fake_ai.prompts[-1] and gryta["beskrivning"] == "Från mormor"
    # En dag före och en efter hamnar i samma plan.
    for days in (1, 4):
        client.post("/recept/mealie/mormors-gryta", data={"till": f"{TODAY + timedelta(days=days)}/middag"})
        assert wait(app) == ""
    made = lager.value("plan")
    assert made["start"] == str(TODAY + timedelta(days=1)) and made["dagar"] == [1, 2, 4]
    assert [d["plats"] for d in made["ratter"]] == ["1-middag", "2-middag", "4-middag"]
    client.post("/veckoplan/godkann")
    assert wait(app) == ""
    assert item(lager, "nötfärs")["need"] == 1500
    assert not server.recipes and {recipe for _day, _type, recipe in server.current()} == {"egen-id"}  # Ingen kopia i Mealie.


def test_own_recipe_replaces_a_dish(linked, lager, member):
    client, app = linked
    plan(client, app)
    before = lager.value("plan")
    till = f"{START + timedelta(days=1)}/middag"
    assert "byter ut" in client.get(f"/recept/mealie/mormors-gryta?till={till}").text
    client.post("/recept/mealie/mormors-gryta", data={"till": till})
    assert wait(app) == ""
    after = lager.value("plan")
    assert after["id"] == before["id"] and after["ratter"][0] == before["ratter"][0]
    assert after["ratter"][1]["titel"] == "Mormors gryta" and not after["godkand"]
    assert member.get("/recept/mealie").status_code == 403


def test_own_recipe_must_be_safe_and_complete(linked, lager):
    client, app = linked
    till = f"{TODAY + timedelta(days=2)}/middag"
    assert "saknar ingredienser" in client.get("/recept/mealie/tom").text
    assert "finns inte i Mealie" in client.get("/recept/mealie/borta").text
    assert client.post("/recept/mealie/mormors-gryta", data={"till": "2020-01-01/middag"}).status_code == 422
    client.post("/installningar", data={"adults": "2", "children": "1", "days": "2", "meals": ["middag"], "equipment": ["ugn"],
                                        "other_allergies": "lök"})
    client.post("/recept/mealie/mormors-gryta", data={"till": till})
    assert "familjen undviker" in wait(app) and not lager.value("plan")


@pytest.mark.parametrize("text, result", [("PT1H20M", 80), ("1 timme 20 minuter", 80), ("30 min", 30), ("1,5 h", 90),
                                          ("en stund", 0), (None, 0)])
def test_time_in_mealie_is_free_text(text, result):
    assert minutes(text) == result
