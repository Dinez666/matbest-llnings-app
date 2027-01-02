"""Matlådorna i frysen, datum som räknas ut, det som går att laga nu, det som har slängts och prishistoriken."""

from datetime import date, datetime, timedelta

import pytest

from app import allergier, hallbarhet
from app.homeassistant import HomeAssistantFel
from app.matlador import use_by
from app.skafferi import Skafferi
from app.tid import SWEDEN
from tests.conftest import PRODUCTS, TODAY, dish, ingredient, product
from tests.test_hemma import put
from tests.test_homeassistant import ADDRESS
from tests.test_mat import prepare
from tests.test_skafferi import item, week

NOON = datetime.combine(TODAY, datetime.min.time(), SWEDEN).replace(hour=12)
OLD = TODAY - timedelta(days=100)
PHONES = {"adress": ADDRESS, "mobiler": "notify.mobile_app_anna, notify.mobile_app_bo"}


@pytest.fixture
def pantry(lager):
    return Skafferi(lager)


def box(client, number, name="Korvstroganoff", portions=2, frozen=TODAY, **extra):
    return client.post("/matlador", data={"nummer": number, "ratt": name, "portioner": portions, "infryst": str(frozen), **extra})


def row(pantry, key):
    return next(r for r in pantry.all() if r["nyckel"] == key)


def test_boxes_are_numbered_and_the_number_is_used_again(client, member, app):
    boxes = app.state.tjanster.boxes
    assert 'name="nummer" value="1"' in member.get("/matlador").text
    assert "Korvstroganoff" in box(member, 1).text and boxes.free_number() == 2
    box(client, 3, "Lasagne")
    assert "Nummer 1 finns redan" in box(client, 1, "Soppa").text and len(boxes.all()) == 2
    first, third = boxes.all()
    box(client, 1, "Lasagne", lada=third["id"])  # Upptaget även när en låda ändras.
    box(client, 2, "Lasagne", 4, OLD, lada=third["id"])
    assert [(b["nummer"], b["portioner"]) for b in boxes.all()] == [(1, 2), (2, 4)]
    client.post(f"/matlador/{first['id']}/portion")
    assert boxes.get(first["id"])["portioner"] == 1
    client.post(f"/matlador/{first['id']}/portion")
    assert boxes.free_number() == 1
    client.post(f"/matlador/{third['id']}/slangd")
    assert not boxes.all() and "Lasagne" in client.get("/kostnad").text and "4 portioner" in client.get("/kostnad").text
    assert client.post(f"/matlador/{third['id']}/uppaten").status_code == 404
    for wrong in ({"number": 0}, {"number": 5, "portions": 0}, {"number": 5, "name": " "},
                  {"number": 5, "frozen": TODAY + timedelta(days=1)}):
        assert box(client, **wrong).status_code == 422


def test_three_months_is_counted_by_the_calendar():
    assert use_by("2026-11-30") == date(2027, 2, 28) and use_by("2026-10-12") == date(2027, 1, 12)


def test_old_boxes_are_shown_and_notified_once(client, home, app, lager):
    t = app.state.tjanster
    box(client, 1, frozen=OLD)
    box(client, 2, "Soppa")
    text = client.get("/").text
    assert "Matlåda 1: Korvstroganoff" in text and "Matlåda 2" not in text
    t.boxes.remind(t.notices, NOON)
    assert not home.sent  # Notiserna är inte påslagna.
    page = client.post("/kopplingar/notiser", data=PHONES).text
    code = lager.value("homeassistant-notiser")["webhook"]
    assert code in page and "action: notify.mobile_app_bo" in page
    client.post("/kopplingar/notiser/prova")
    assert home.sent.pop()[1]["text"] == "Notiserna fungerar."
    assert code in t.keys.secrets()  # Stryks om någon råkar klistra in den bland önskemålen till AI:n.
    t.boxes.remind(t.notices, NOON.replace(hour=3))
    assert not home.sent
    home.status = 500
    with pytest.raises(HomeAssistantFel):
        t.boxes.remind(t.notices, NOON)
    home.status = 200
    home.sent.clear()
    for _twice in range(2):
        t.boxes.remind(t.notices, NOON)
    assert home.sent == [(f"/api/webhook/{code}", {"titel": "Mer än 3 månader i frysen", "text": "Matlåda 1: Korvstroganoff"})]
    # Ett annat datum ger en ny påminnelse.
    box(client, 1, frozen=OLD + timedelta(days=1), lada=t.boxes.all()[0]["id"])
    t.boxes.remind(t.notices, NOON)
    assert len(home.sent) == 2
    client.post("/kopplingar/notiser/koppla-fran")
    assert code not in client.get("/kopplingar").text and client.post("/kopplingar/notiser/prova").status_code == 422
    assert client.post("/kopplingar/notiser", data={**PHONES, "mobiler": "notify.x; skriv"}).status_code == 422


@pytest.mark.parametrize("name, days", [
    ("kycklingfilé", 2), ("kycklingkorv", 7), ("köttfärs", 2), ("köttfärssås", 3), ("färska räkor", 1), ("rostbiff", 3),
    ("gräddfil", 10), ("mjölk", 7), ("ost", 30), ("ägg", 28), ("äggplanta", 7), ("gul lök", 21), ("gräslök", 5), ("okänt", 3),
    ("strömming", 1), ("ostron", 1), ("ostronskivling", 7), ("getost", 30), ("hamburgare", 2), ("hamburgerbröd", 5), ("lever", 2),
    ("leverpastej", 7), ("salsiccia", 2), ("ankbröst", 2), ("oxfilé", 3), ("sojasås", 60), ("soja", 60), ("sojamjölk", 7),
    ("inlagd sill", 30), ("senapssill", 30), ("jordgubbssylt", 60), ("mango chutney", 60), ("tomatketchup", 60), ("pesto", 30)])
def test_how_long_food_keeps(name, days):
    assert hallbarhet.last_day(name, "kyl", TODAY) == str(TODAY + timedelta(days=days))


@pytest.mark.parametrize("name, days", [
    ("honungsmarinerad kycklingfilé", 2), ("kycklingfilé honung & senap", 2), ("pestokyckling", 2),
    ("senapsmarinerad fläskfilé", 3), ("lax med senapssås", 1), ("lax i sojasås", 1), ("räksallad med majonnäs", 1),
    ("köttfärs med ketchup", 2),
    ("honungsrostad skinka", 7), ("yoghurt med honung", 10), ("honungsmelon", 7), ("sirapslimpa", 5), ("pasta med pesto", 3),
    ("pastasallad med dressing", 5), ("gryta med senap", 3), ("kalvsylta", 7), ("äggröra", 3), ("ostmacka", 3)])
def test_honey_and_mustard_do_not_make_food_keep_longer(name, days):
    """Rå kyckling fick 60 dagar i kylen bara för att den var marinerad i honung."""
    assert hallbarhet.last_day(name, "kyl", TODAY) == str(TODAY + timedelta(days=days))
    assert hallbarhet.last_day(name, "tinad", TODAY) <= str(TODAY + timedelta(days=7))


def test_raw_fish_and_shellfish_never_keep_longer_than_a_day():
    sea = [allergier.PATTERNS[key] for key in ("fisk", "kraftdjur", "blotdjur")]
    raw = [word for word in allergier.RAW if any(pattern.search(word) for pattern in sea) and word != "ansjoser"]
    tomorrow = str(TODAY + timedelta(days=1))
    assert len(raw) > 60 and not [word for word in raw if hallbarhet.last_day(word, "kyl", TODAY) > tomorrow]


def test_what_is_left_counts_as_opened(client, app, lager, fake_ai, pantry, monkeypatch):
    monkeypatch.setitem(PRODUCTS, "vispgrädde", [product("4", "Vispgrädde", 20, 5, "dl")])
    prepare(client)
    week(client, app, fake_ai, ingredient("vispgrädde", 200, "ml"))
    client.post(f"/inkop/{item(lager, 'vispgrädde')['id']}/klar", data={"klar": "1"})
    key, = pantry.rests()
    put(client, "vispgrädde", "300", "ml", rest=key)
    left, = pantry.all()
    assert (left["bast_fore"], left["oppnad"]) == (str(TODAY + timedelta(days=6)), str(TODAY))


def test_dates_follow_what_happens_to_the_food(client, pantry):
    put(client, "grädde", "300", "ml")
    assert "Håller ungefär till" in client.get("/skafferi").text

    def handle(key, action):
        return client.post("/skafferi/gor", data={"nyckel": key, "gor": action}).status_code

    def state(key):
        found = row(pantry, key)
        return found["bast_fore"], found["ungefar"], found["oppnad"]

    def day(count):
        return str(TODAY + timedelta(days=count))

    key, = [r["nyckel"] for r in pantry.all()]
    frozen = key.replace("kyl", "frys")
    assert state(key) == (day(10), 1, None)
    handle(key, "oppna")
    assert state(key) == (day(6), 1, str(TODAY)) and "Öppnad" in client.get("/skafferi").text
    handle(key, "frys")
    assert state(frozen) == (day(60), 1, None) and handle(frozen, "oppna") == 422
    handle(frozen, "tina")
    assert state(key) == (day(2), 1, None)
    # Datumet på förpackningen gäller, och öppnas den strax innan blir det inte senare.
    client.post("/skafferi/mangd", data={"nyckel": key, "mangd": "300", "enhet": "ml", "plats": "kyl", "datum": day(1)})
    handle(key, "oppna")
    assert state(key) == (day(1), 0, str(TODAY))
    assert handle(key, "koka") == 422
    put(client, "ris", "500", place="skafferi")
    assert state("ris") == (None, 0, None) and handle("ris", "frys") == 422


def test_favorites_show_what_can_be_cooked(client, lager, pantry):
    lager.add_favorite(dish("1-middag", "Biff", ingredient("biff", 400), ingredient("dill", 10)))
    lager.add_favorite(dish("1-middag", "Lax", ingredient("lax", 400), ingredient("salt", 5, pantry=True)))
    put(client, "lax", "380", place="frys", date=TODAY + timedelta(days=30))
    text = client.get("/recept").text
    assert text.index("Lax") < text.index("Biff") and "om basvarorna finns" in text and "2 varor saknas" in text
    chosen = {f["titel"]: f["id"] for f in lager.favorites()}
    assert "Saknas: biff, dill" in client.get(f"/recept/{chosen['Biff']}").text
    assert "Kontrollera: salt" in client.get(f"/recept/{chosen['Lax']}").text
    client.post("/skafferi", data={"vara": "Salt"})
    assert "Allt finns hemma" in client.get(f"/recept/{chosen['Lax']}").text


def test_todays_dinner_shows_what_is_missing(client, app, lager, fake_ai):
    prepare(client)
    week(client, app, fake_ai, ingredient("nötfärs", 400))
    assert "Saknas:" not in client.get("/").text  # Måltiden är inte i dag.
    lager.set("plan", {**lager.value("plan"), "start": str(TODAY)})
    assert "Saknas: nötfärs" in client.get("/").text
    client.post(f"/inkop/{item(lager, 'nötfärs')['id']}/klar", data={"klar": "1"})
    assert "Allt finns hemma" in client.get("/").text


def test_thrown_food_costs_what_it_did_last(client, member, app, lager, fake_ai, pantry):
    prepare(client)
    week(client, app, fake_ai, ingredient("nötfärs", 400))
    client.post(f"/inkop/{item(lager, 'nötfärs')['id']}/klar", data={"klar": "1"})
    bought, = lager.purchases()
    put(client, "nötfärs", "250")
    member.post("/skafferi/slangt", data={"nyckel": "nötfärs|kyl"})
    thrown, = lager.waste()
    assert thrown["pris"] == pytest.approx(bought["pris"] / bought["mangd"] * 250) and not pantry.all()
    assert "Slängt" in client.get("/kostnad").text
    client.post(f"/kostnad/slangt/{thrown['id']}/ta-bort")
    assert not lager.waste() and client.post("/skafferi/slangt", data={"nyckel": "nötfärs|kyl"}).status_code == 422


def test_the_list_tells_when_a_price_has_changed(client, app, lager, fake_ai, monkeypatch):
    monkeypatch.setitem(PRODUCTS, "laxfilé", [product("5", "Laxfilé", 100, 500)])
    lager.add_purchase("2026-01-10", "Laxfilé", 80, "Butiken", "laxfilé", 500, "g")
    prepare(client)
    week(client, app, fake_ai, ingredient("laxfilé", 500))
    text = client.get("/inkop").text
    assert "Dyrare än sist." in text and "80 kr" in text
    history = client.get("/kostnad/vara?nyckel=laxfilé").text
    assert "160 kr/kg" in history and client.get("/kostnad/vara?nyckel=x").status_code == 404
    lager.add_purchase("2026-02-10", "Laxfilé", 98, "Butiken", "laxfilé", 500, "g")
    assert "än sist." not in client.get("/inkop").text
