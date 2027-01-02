"""Inköpslistan när veckan ändras, görs om eller tas bort medan familjen handlar."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app import prisdata
from app.ai import Ai
from app.kalender import SWEDEN
from app.lager import Lager
from app.main import create_app
from app.mealie import Mealie
from app.primat import Primat
from app.skafferi import Skafferi
from tests.conftest import PRODUCTS, START, dish, ingredient, product, wait
from tests.test_kopplingar import FakeMealie
from tests.test_mat import plan, prepare


def day(offset):
    return (datetime.now(SWEDEN).date() + timedelta(days=offset)).isoformat()


def approve(client, app):
    client.post("/veckoplan/godkann")
    assert wait(app) == ""


def week(client, app, fake_ai, *dishes, **form):
    fake_ai.answers = [list(dishes)]
    assert plan(client, app, **form) == ""
    approve(client, app)


def find(lager, name):
    return next(i for i in lager.shopping() if i["name"] == name)


def tick(client, lager, name, on=1):
    return client.post(f"/inkop/{find(lager, name)['id']}/klar", data={"klar": on}, follow_redirects=False)


def change(lager, slot, *ingredients):
    """Byter ut en rätt i planen, som en administratör gör mitt i veckan."""
    saved = lager.value("plan")
    dishes = [{**d, "ingredienser": list(ingredients)} if d["plats"] == slot else d for d in saved["ratter"]]
    lager.set("plan", {**saved, "ratter": dishes, "godkand": False})


def test_what_is_bought_stays_ticked_when_the_week_is_approved_again(client, member, app, fake_ai, lager):
    prepare(client)
    week(client, app, fake_ai, dish("1-middag", "Färs", ingredient("nötfärs")), dish("2-middag", "Lök", ingredient("gul lök")))
    tick(member, lager, "nötfärs")
    change(lager, "2-middag", ingredient("potatis"))
    approve(client, app)
    assert (find(lager, "nötfärs")["done"], find(lager, "nötfärs")["done_by"]) == (True, "Bo")
    assert not find(lager, "potatis")["done"] and {i["name"] for i in lager.shopping()} == {"nötfärs", "potatis"}


def test_only_the_rest_is_bought_when_the_new_dish_needs_more(client, app, fake_ai, lager):
    prepare(client)
    week(client, app, fake_ai, dish("1-middag", "Färs", ingredient("nötfärs")), dish("2-middag", "Lök", ingredient("gul lök")))
    tick(client, lager, "nötfärs")
    change(lager, "2-middag", ingredient("nötfärs", 1000))
    approve(client, app)
    meat = find(lager, "nötfärs")
    assert (meat["done"], meat["have"], meat["missing"], meat["products"][0]["count"]) == (False, 500, 1000, 2)
    assert "Ni har ungefär 500 g. Det saknas 1 kg." in client.get("/inkop").text
    # Det som köptes först räknas fortfarande när veckan godkänns en tredje gång.
    tick(client, lager, "nötfärs")
    approve(client, app)
    assert find(lager, "nötfärs")["done"]
    change(lager, "2-middag", ingredient("nötfärs", 2000))
    approve(client, app)
    assert find(lager, "nötfärs")["missing"] == 1000


def rests(lager):
    return {rest["namn"]: rest["mangd"] for rest in Skafferi(lager).rests().values()}


def answer(client, lager, save=True):
    """Svarar på frågan om det som blir över: lägger det i kylen eller säger att inget är kvar."""
    (key, rest), = Skafferi(lager).rests().items()
    if save:
        client.post("/skafferi/ny", data={"vara": rest["namn"], "mangd": rest["mangd"], "plats": "kyl", "rest": key})
    else:
        client.post("/skafferi/rest", data={"rest": key})
    assert not rests(lager)


def test_fresh_food_for_a_swapped_dish_is_asked_about(client, app, fake_ai, lager):
    """Färsen är redan köpt när rätten byts ut. Den ligger inte i skafferiet, så annars glöms den bort."""
    prepare(client)
    week(client, app, fake_ai, dish("1-middag", "Färs", ingredient("nötfärs", 450)),
         dish("2-middag", "Lök", ingredient("gul lök", 900), ingredient("salt", 5, pantry=True)))
    client.post("/inkop/lagg-till", data={"vara": "Blöjor"})
    for name in ("nötfärs", "Blöjor"):
        tick(client, lager, name)
    assert not rests(lager)  # 50 g över är för lite att fråga om.
    change(lager, "1-middag", ingredient("potatis"))
    change(lager, "2-middag", ingredient("potatis"))  # Löken är inte köpt, så den behöver ingen fråga.
    for _twice in range(2):
        approve(client, app)
        assert rests(lager) == {"nötfärs": 500} and "Blir det här över?" in client.get("/skafferi").text
        assert "Blir det här över?</strong> nötfärs" in client.get("/inkop").text
    answer(client, lager)
    approve(client, app)
    saved, = Skafferi(lager).all()
    assert not rests(lager) and (saved["nyckel"], saved["mangd"]) == ("nötfärs|kyl", 500)
    # Förpackningen är hel, men den kan ha legat i kylen några dagar.
    assert (saved["oppnad"], saved["bast_fore"]) == (None, day(1))


def test_food_that_is_bought_is_enough_when_the_dish_comes_back(client, app, fake_ai, lager):
    prepare(client)
    week(client, app, fake_ai, dish("1-middag", "Ett", ingredient("nötfärs")), dish("2-middag", "Två", ingredient("gul lök")))
    tick(client, lager, "nötfärs")
    change(lager, "1-middag", ingredient("potatis"))
    approve(client, app)
    change(lager, "1-middag", ingredient("nötfärs", 1000))
    approve(client, app)
    meat = find(lager, "nötfärs")
    assert not rests(lager) and (meat["have"], meat["missing"], meat["products"][0]["count"]) == (500, 500, 1)
    change(lager, "1-middag", ingredient("nötfärs"))
    approve(client, app)
    assert find(lager, "nötfärs")["done"]
    change(lager, "1-middag", ingredient("potatis"))
    approve(client, app)
    answer(client, lager, save=False)
    change(lager, "1-middag", ingredient("nötfärs"))
    approve(client, app)
    assert not find(lager, "nötfärs")["done"]  # Inget var kvar, så den måste köpas igen.


def test_the_question_follows_what_the_dishes_need(client, app, fake_ai, lager):
    prepare(client)
    week(client, app, fake_ai, dish("1-middag", "Ett", ingredient("nötfärs")), dish("2-middag", "Två", ingredient("nötfärs")))
    tick(client, lager, "nötfärs")
    for part, over in ((ingredient("potatis"), {"nötfärs": 500}), (ingredient("nötfärs"), {}),
                       (ingredient("potatis"), {"nötfärs": 500})):
        change(lager, "1-middag", part)
        approve(client, app)
        assert find(lager, "nötfärs")["done"] and rests(lager) == over
    # Det som läggs i kylen är inte det som den andra rätten ska använda.
    answer(client, lager)
    approve(client, app)
    row, = Skafferi(lager).all()
    assert find(lager, "nötfärs")["done"] and not rests(lager) and (row["mangd"], row["kvar"]) == (500, 500)
    # Behövs det ändå räcker det som är köpt ihop med det i kylen.
    change(lager, "1-middag", ingredient("nötfärs"))
    for _twice in range(2):
        approve(client, app)
        row, = Skafferi(lager).all()
        assert find(lager, "nötfärs")["home"] and (row["mangd"], row["kvar"]) == (500, 0)


def test_food_that_is_already_cooked_is_not_asked_about(client, app, fake_ai, lager):
    prepare(client)
    week(client, app, fake_ai, dish("1-middag", "Ett", ingredient("nötfärs")), dish("2-middag", "Två", ingredient("nötfärs")))
    tick(client, lager, "nötfärs")
    client.post(f"/maltid/{START}/middag/lagat")
    approve(client, app)
    assert not rests(lager)
    tick(client, lager, "nötfärs", 0)
    tick(client, lager, "nötfärs")
    assert not rests(lager)
    change(lager, "2-middag", ingredient("potatis"))
    approve(client, app)
    assert rests(lager) == {"nötfärs": 500}


def test_an_answer_from_an_older_version_is_not_asked_for_again(client, app, fake_ai, lager):
    prepare(client, days="1")
    week(client, app, fake_ai, dish("1-middag", "Ett", ingredient("nötfärs", 300)))
    tick(client, lager, "nötfärs")
    assert rests(lager) == {"nötfärs": 200}
    answer(client, lager)
    with lager.db() as db:
        db.execute("UPDATE inkop SET vara = json_remove(vara, '$.got', '$.apart')")
    for _twice in range(2):
        approve(client, app)
        assert find(lager, "nötfärs")["done"] and not rests(lager) and stock(lager) == {"nötfärs|kyl": 200}


def test_a_new_week_starts_without_ticks(client, app, fake_ai, lager):
    prepare(client, days="1")
    for _ in range(2):
        week(client, app, fake_ai, dish("1-middag", "Färs", ingredient("nötfärs")))
        assert not find(lager, "nötfärs")["done"]
        tick(client, lager, "nötfärs")


def test_an_old_page_cannot_tick_the_wrong_item(client, app, fake_ai, lager):
    prepare(client, days="1")
    week(client, app, fake_ai, dish("1-middag", "Ett", ingredient("potatis")))
    old, before = find(lager, "potatis")["id"], client.get("/inkop/klara").json()["version"]
    assert f'data-version="{before}"' in client.get("/inkop").text and f'data-version="{before}"' in client.get("/bestall").text
    week(client, app, fake_ai, dish("1-middag", "Två", ingredient("nötfärs")))
    response = client.post(f"/inkop/{old}/klar", data={"klar": 1})
    assert response.status_code == 404 and "Inköpslistan har ändrats" in response.text and 'href="/inkop"' in response.text
    assert not find(lager, "nötfärs")["done"]
    after = client.get("/inkop/klara").json()["version"]
    assert after != before
    tick(client, lager, "nötfärs")
    assert client.get("/inkop/klara").json()["version"] == after  # En bock är ingen ny lista.
    client.post("/inkop/lagg-till", data={"vara": "Blöjor"})
    assert client.get("/inkop/klara").json()["version"] != after


def test_a_list_from_an_older_version_gets_numbers_that_are_never_reused(tmp_path):
    path = tmp_path / "matapp.db"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE inkop (id INTEGER PRIMARY KEY, vara TEXT NOT NULL, klar INTEGER NOT NULL DEFAULT 0, "
                   "klar_av TEXT, egen INTEGER NOT NULL DEFAULT 0)")
        db.execute("""INSERT INTO inkop VALUES (3, '{"name": "Blöjor"}', 1, 'Bo', 1), (7, '{"name": "salt"}', 0, NULL, 0)""")
    lager = Lager(path)
    assert [(i["id"], i["name"], i["done"], i["done_by"], i["manual"]) for i in lager.shopping()] == [
        (3, "Blöjor", True, "Bo", True), (7, "salt", False, None, False)]
    lager.replace_shopping([{"name": "peppar"}])
    lager = Lager(path)
    lager.replace_shopping([{"name": "socker"}])
    assert [i["id"] for i in lager.shopping()] == [3, 9]


def test_the_sum_leaves_out_what_is_at_home(client, app, fake_ai, lager, monkeypatch):
    monkeypatch.setitem(PRODUCTS, "spaghetti", [product("9", "Spaghetti", 20)])
    prepare(client, days="1")
    week(client, app, fake_ai, dish("1-middag", "Pasta", ingredient("spaghetti"), ingredient("nötfärs")))
    assert "Ungefär 80 kr" in client.get("/inkop").text
    client.post(f"/inkop/{find(lager, 'spaghetti')['id']}/hemma", data={"finns": 1})
    assert "Ungefär 60 kr" in client.get("/inkop").text


def test_a_staple_in_only_one_of_the_dishes_is_one_row(client, app, fake_ai, lager):
    prepare(client)
    week(client, app, fake_ai, dish("1-middag", "Ett", ingredient("vetemjöl", 25, pantry=True)),
         dish("2-middag", "Två", ingredient("vetemjöl", 300)))
    assert [(i["name"], i["need"], i["pantry"]) for i in lager.shopping()] == [("vetemjöl", 325, True)]


def test_the_list_keeps_its_store_when_the_family_changes_store(client, app, fake, fake_ai, lager, monkeypatch):
    monkeypatch.setitem(PRODUCTS, "salt", [product("7", "Salt", 10, 1, "kg")])
    prepare(client, days="1")
    week(client, app, fake_ai, dish("1-middag", "Ett", ingredient("nötfärs"), ingredient("salt", 5, pantry=True)))
    client.post("/butik", data={"butik": "coop:2001"})
    client.post(f"/inkop/{find(lager, 'salt')['id']}/hemma", data={"finns": 0})
    client.post(f"/inkop/{find(lager, 'nötfärs')['id']}/byt", data={"produkt": "2"})
    assert "salt" in lager.value("sok:willys:1001") and lager.value("sok:coop:2001") is None
    assert lager.value("varuval") == {"willys:1001": {"nötfärs": "2"}}


def test_missing_prices_can_be_fetched_again(client, member, app, fake, fake_ai, lager):
    """Veckan är redan godkänd när kvoten tar slut, så utan knappen gick det inte att göra om listan."""
    prepare(client)
    fake_ai.answers = [[dish("1-middag", "Ett", ingredient("nötfärs"), ingredient("potatis")),
                        dish("2-middag", "Två", ingredient("gul lök"))]]
    assert plan(client, app) == ""
    fake.error = "daily_row_budget_exceeded"
    client.post("/veckoplan/godkann")
    assert "gratiskvot" in wait(app)
    page = client.get("/inkop").text
    again = 'action="/veckoplan/godkann"'
    assert "3 varor är inte uppslagna i butiken än." in page and again in page
    assert again not in member.get("/inkop").text  # Bara den som planerar får godkänna.
    fake.error = None
    tick(client, lager, "gul lök")
    approve(client, app)
    page = client.get("/inkop").text
    assert find(lager, "nötfärs")["products"] and find(lager, "gul lök")["done"]
    # Potatisen finns inte i butiken, och det blir inte bättre av att försöka igen.
    assert find(lager, "potatis")["searched"] and again not in page


def test_a_long_list_waits_for_the_shop(client, app, fake, fake_ai, lager, monkeypatch):
    """Primat tillåter 60 anrop i minuten, och två veckor kan ha fler nya varor än så."""
    prepare(client, days="1")
    fake_ai.answers = [[dish("1-middag", "Ett", ingredient("nötfärs"), ingredient("gul lök"))]]
    assert plan(client, app) == ""
    fake.error, waits = "rate_limited", []

    def sleep(seconds):
        waits.append(seconds)
        fake.error = "rate_limited" if len(waits) < 3 else None

    monkeypatch.setattr(prisdata, "time", SimpleNamespace(sleep=sleep))
    approve(client, app)
    assert waits == [60] * 3 and all(i["products"] for i in lager.shopping())
    # Den som står och väntar på sidan får ett besked direkt.
    fake.error = "rate_limited"
    client.post(f"/inkop/{find(lager, 'nötfärs')['id']}/byt", data={"produkt": "2"})
    assert len(waits) == 3


def test_the_list_can_be_made_again_for_another_store(client, app, fake_ai, lager):
    prepare(client, days="1")
    week(client, app, fake_ai, dish("1-middag", "Ett", ingredient("nötfärs")))
    client.post("/butik", data={"butik": "coop:2001"})
    page = client.get("/inkop").text
    assert "Listan gäller Willys Sävja Eken, men ni har bytt till Coop Uppsala Centrum." in page and "Gör om listan" in page
    approve(client, app)
    assert lager.value("inkopsinfo")["nyckel"] == "coop:2001" and "Gör om listan" not in client.get("/inkop").text
    client.post("/butik", data={"butik": "dk:netto"})  # Rätterna har svenska ord, så de går inte att slå upp i Danmark.
    assert "Gör om listan" not in client.get("/inkop").text


def test_the_page_follows_the_work_without_reloading(client, member, app):
    prepare(client)
    assert "http-equiv" not in client.get("/inkop").text
    app.state.jobb.running, app.state.jobb.text = True, "Letar upp varor, 3 av 40"
    for path in ("/", "/inkop", "/kopplingar", "/erbjudanden"):
        text = client.get(path).text
        # Utan JavaScript laddas sidan om som förut.
        assert text.count("http-equiv") == 1
        assert f'<noscript><meta http-equiv="refresh" content="4;url={path}"></noscript>' in text
        assert f'<main data-sida="{path}"' in text and '<span id="jobb">Letar upp varor, 3 av 40 …</span>' in text
    assert member.get("/jobb").json() == {"running": True, "text": "Letar upp varor, 3 av 40"}
    app.state.jobb.running = False
    assert member.get("/jobb").json()["running"] is False


@pytest.fixture
def server():
    return FakeMealie()


@pytest.fixture
def linked(client, lager, fake, fake_ai, server):
    """Appen kopplad till Mealie, och en inloggad administratör."""
    app = create_app(lager, Primat("nyckel", transport=httpx.MockTransport(fake)),
                     Ai(lager, {"OLLAMA_URL": "http://ollama"}, httpx.MockTransport(fake_ai)),
                     mealie=Mealie(lager, "http://mealie", "nyckel", httpx.MockTransport(server)), off_pause=0)
    return app, TestClient(app, cookies=client.cookies)


def remove_all(client, app, lager):
    client.post("/veckoplan/valda", data={"plats": [d["plats"] for d in lager.value("plan")["ratter"]], "gor": "ta-bort"})
    return wait(app)


def test_a_removed_week_disappears_everywhere(linked, server, lager, fake_ai):
    app, admin = linked
    prepare(admin)
    admin.post("/skafferi", data={"vara": "Pasta"})
    admin.post("/inkop/lagg-till", data={"vara": "Blöjor"})
    week(admin, app, fake_ai, dish("1-middag", "Ett", ingredient("spaghetti")), dish("2-middag", "Två"))
    assert len(server.current()) == 2 and len(lager.value("kalender")) == 2 and Skafferi(lager).all()[0]["behov"] == 500
    assert remove_all(admin, app, lager) == ""
    assert lager.value("plan") is None and lager.value("kalender") == [] and server.current() == []
    assert [i["name"] for i in lager.shopping()] == ["Blöjor"]
    assert Skafferi(lager).all()[0]["behov"] == 0


def test_eaten_meals_stay_when_the_rest_of_the_week_is_removed(client, app, fake_ai, lager):
    prepare(client, days="3")
    fake_ai.answers = [[dish(f"{n}-middag", f"Rätt {n}") for n in (1, 2, 3)]]
    assert plan(client, app) == ""
    lager.set("plan", {**lager.value("plan"), "start": day(-1)})  # Det går inte att planera bakåt i tiden.
    approve(client, app)
    # Dagens middag tas bort först, så att testet inte beror på vad klockan är.
    client.post("/veckoplan/valda", data={"plats": "2-middag", "gor": "ta-bort"})
    approve(client, app)
    remove_all(client, app, lager)
    assert [e["ratt"]["titel"] for e in lager.value("kalender")] == ["Rätt 1"]


def test_what_is_cooked_early_stays_and_what_is_bought_is_asked_about(client, app, fake_ai, lager):
    """Middagen är lagad före middagstid när resten av veckan tas bort."""
    prepare(client)
    week(client, app, fake_ai, dish("1-middag", "Ett", ingredient("nötfärs")), dish("2-middag", "Två", ingredient("nötfärs")))
    tick(client, lager, "nötfärs")
    client.post(f"/maltid/{START}/middag/lagat")
    remove_all(client, app, lager)
    assert [e["ratt"]["titel"] for e in lager.value("kalender")] == ["Ett"] and "Ett" in client.get("/").text
    assert not lager.shopping() and rests(lager) == {"nötfärs": 500}


def test_removing_a_suggestion_leaves_the_approved_week(client, app, fake_ai, lager):
    prepare(client, days="1")
    week(client, app, fake_ai, dish("1-middag", "Godkänd"))
    fake_ai.answers = [[dish("1-middag", "Förslag")]]
    plan(client, app)
    remove_all(client, app, lager)
    assert [e["ratt"]["titel"] for e in lager.value("kalender")] == ["Godkänd"] and lager.shopping()


def test_everything_is_ticked_at_once_and_can_be_undone(client, member, app, fake_ai, lager):
    prepare(client)
    week(client, app, fake_ai, dish("1-middag", "Färs", ingredient("nötfärs"), ingredient("gul lök", 200),
                                    ingredient("salt", 5, pantry=True)))
    tick(client, lager, "nötfärs")
    seen = [i["id"] for i in lager.shopping()]
    client.post("/inkop/lagg-till", data={"vara": "Kaffe"})  # Skrevs upp efter att sidan öppnades.
    page = member.post("/inkop/alla-klara", data={"vara": [*seen, 999], "klar": 1}).text
    buyers = {i["name"]: i["done_by"] for i in lager.shopping()}
    assert buyers == {"nötfärs": "Anna", "gul lök": "Bo", "salt": None, "Kaffe": None}
    lok = find(lager, "gul lök")["id"]
    assert "Allt är avbockat." in page and page.count(f'name="vara" value="{lok}"') == 1
    assert f'name="vara" value="{find(lager, "nötfärs")["id"]}"' not in page  # Ångra rör inte det som var köpt innan.
    member.post("/inkop/alla-klara", data={"vara": [lok], "klar": 0})
    assert find(lager, "nötfärs")["done"] and not find(lager, "gul lök")["done"]


def test_the_page_has_the_lines_to_copy(client, lager):
    client.post("/inkop/lagg-till", data={"vara": 'Kaffe "mörk" <1 kg>'})
    page = client.get("/inkop").text
    assert 'data-rad="Kaffe &#34;mörk&#34; &lt;1 kg&gt;"' in page and "Kopiera listan" in page and "Allt inköpt" in page
    tick(client, lager, 'Kaffe "mörk" <1 kg>')
    assert "Allt inköpt" not in client.get("/inkop").text


def test_own_items_that_are_bought_leave_with_the_week(client, app, fake_ai, lager):
    prepare(client, days="1")
    for name in ("Blöjor", "Kaffe"):
        client.post("/inkop/lagg-till", data={"vara": name})
    week(client, app, fake_ai, dish("1-middag", "Ett", ingredient("nötfärs")))
    tick(client, lager, "Blöjor")
    approve(client, app)  # Samma vecka igen. Då syns det fortfarande vad som är köpt.
    assert find(lager, "Blöjor")["done"]
    week(client, app, fake_ai, dish("1-middag", "Två", ingredient("nötfärs")))
    assert [i["name"] for i in lager.shopping() if i["manual"]] == ["Kaffe"]


@pytest.fixture
def pasta(monkeypatch):
    monkeypatch.setitem(PRODUCTS, "spaghetti", [product("9", "Spaghetti", 20), product("10", "Spaghetti Stor", 35, 1000)])


def stock(lager):
    return {row["nyckel"]: row["mangd"] for row in Skafferi(lager).all()}


def test_a_swap_after_the_tick_changes_what_was_bought(client, app, fake_ai, lager, pasta):
    prepare(client, days="1")
    client.post("/skafferi/ny", data={"vara": "spaghetti", "mangd": "400", "enhet": "g", "plats": "skafferi"})
    week(client, app, fake_ai, dish("1-middag", "Pasta", ingredient("spaghetti", 900)))
    tick(client, lager, "spaghetti")
    assert stock(lager) == {"pasta": 900}
    client.post(f"/inkop/{find(lager, 'spaghetti')['id']}/byt", data={"produkt": "10"})
    assert stock(lager) == {"pasta": 1400} and [(p["vara"], p["pris"]) for p in lager.purchases()] == [("Spaghetti Stor", 35)]
    assert (find(lager, "spaghetti")["done"], find(lager, "spaghetti")["done_by"]) == (True, "Anna")
    tick(client, lager, "spaghetti", 0)
    assert stock(lager) == {"pasta": 400} and not lager.purchases()


def test_an_undone_tick_leaves_what_was_already_home(client, app, fake_ai, lager, monkeypatch):
    """Butiken säger inte hur mycket som är i förpackningen, så mängden blir okänd tills bocken ångras."""
    monkeypatch.setitem(PRODUCTS, "krossade tomater", [product("6", "Krossade tomater", 10, None, None)])
    prepare(client, days="1")
    for amount, place in (("200", "skafferi"), ("300", "frys")):
        client.post("/skafferi/ny", data={"vara": "krossade tomater", "mangd": amount, "enhet": "g", "plats": place})
    before = stock(lager)
    week(client, app, fake_ai, dish("1-middag", "Sås", ingredient("krossade tomater", 800)))
    tick(client, lager, "krossade tomater")
    assert stock(lager) == {**before, "krossade tomater": None}
    tick(client, lager, "krossade tomater", 0)
    assert stock(lager) == before


def test_a_tick_from_an_older_version_can_be_undone(client, app, fake_ai, lager, pasta):
    prepare(client, days="1")
    week(client, app, fake_ai, dish("1-middag", "Pasta", ingredient("spaghetti", 900)))
    tick(client, lager, "spaghetti")
    with lager.db() as db:
        db.execute("UPDATE inkop SET vara = json_remove(vara, '$.stocked')")
    tick(client, lager, "spaghetti", 0)
    assert not stock(lager)
