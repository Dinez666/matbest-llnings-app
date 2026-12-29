"""Kalenderlänken och Mealie."""

import json
import logging
from datetime import date, datetime, time, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.kalender import SWEDEN, Kalender
from app.mealie import Mealie, MealieFel
from tests.conftest import START, dish, wait
from tests.test_mat import plan as make_plan
from tests.test_mat import prepare


def week(*dishes, start=None):
    return {"start": (start or datetime.now(SWEDEN).date()).isoformat(), "ratter": list(dishes)}


def unfold(ics):
    return ics.replace("\r\n ", "")


class FakeMealie:
    def __init__(self):
        self.recipes, self.own, self.meals, self.status = {}, {}, {}, None

    def __call__(self, request):
        path = request.url.path.removeprefix("/api")
        assert request.headers["authorization"] == "Bearer nyckel"
        if self.status:
            return httpx.Response(self.status, json={})
        if path == "/users/self":
            return httpx.Response(200, json={"fullName": "Anna", "groupSlug": "hemma"})
        if path == "/recipes/create/html-or-json":
            slug = f"recept-{len(self.recipes) + 1}"
            self.recipes[slug] = json.loads(json.loads(request.content)["data"])
            return httpx.Response(201, json=slug)
        if path.startswith("/recipes/"):
            slug = path.rsplit("/", 1)[1]
            if slug in self.own:
                return httpx.Response(200, json=self.own[slug])
            return httpx.Response(200, json={"id": f"id-{slug}"}) if slug in self.recipes else httpx.Response(404)
        if path == "/recipes":
            found = [r for r in self.own.values() if request.url.params["search"].lower() in r["name"].lower()]
            return httpx.Response(200, json={"items": found})
        if request.method == "POST":
            entry_id = len(self.meals) + 100
            self.meals[entry_id] = json.loads(request.content)
            return httpx.Response(201, json={"id": entry_id})
        found = self.meals.get(int(path.rsplit("/", 1)[1]))
        if not found or found.get("borta"):
            return httpx.Response(404)
        found["borta"] = True
        return httpx.Response(200, json={})

    def current(self):
        return sorted((m["date"], m["entryType"], m["recipeId"]) for m in self.meals.values() if not m.get("borta"))


@pytest.fixture
def server():
    return FakeMealie()


@pytest.fixture
def mealie(lager, server):
    return Mealie(lager, "http://mealie:9000/", "nyckel", httpx.MockTransport(server))


def test_calendar_file(lager):
    calendar = Kalender(lager)
    # 25 oktober 2026 går klockan över till vintertid.
    calendar.lager.set("kalender", [
        {"datum": day, "maltid": "middag", "ratt": {**dish("1-middag", "Gryta; med, ål\nX"), "portioner": 3}}
        for day in ("2026-10-24", "2026-10-25")])
    ics = calendar.ics()
    assert all(len(line.encode()) <= 75 for line in ics.split("\r\n"))
    text = unfold(ics)
    assert "DTSTART:20261024T153000Z" in text and "DTSTART:20261025T163000Z" in text
    assert r"SUMMARY:Middag: Gryta\; med\, ål\nX" in text and "500 g nötfärs" in text
    assert text.count("BEGIN:VEVENT") == text.count("END:VEVENT") == 2


def test_new_week_only_replaces_its_own_days(lager):
    calendar, today = Kalender(lager), datetime.now(SWEDEN).date()
    calendar.publish(week(dish("1-middag", "A"), dish("2-middag", "B"), dish("3-middag", "C")))
    calendar.publish(week(dish("1-middag", "D"), dish("1-lunch", "E"), start=today + timedelta(days=1)))
    assert [e["ratt"]["titel"] for e in calendar.entries()] == ["A", "E", "D", "C"]
    upcoming = calendar.upcoming()
    assert upcoming["idag"] == {"middag": "A"} and upcoming["imorgon"] == {"lunch": "E", "middag": "D"}
    assert len(upcoming["vecka"]) == 4


def test_link_works_without_login_until_it_is_replaced(client, app, lager):
    prepare(client)
    make_plan(client, app)
    visitor = TestClient(app)
    path = f"/kalender/{Kalender(lager).token()}"
    assert "VEVENT" not in visitor.get(path + ".ics").text  # Förslag syns först när de är godkända.
    client.post("/veckoplan/godkann")
    wait(app)
    response = visitor.get(path + ".ics")
    assert response.headers["content-type"].startswith("text/calendar")
    begins = datetime.combine(START, time(17, 30), SWEDEN).astimezone(timezone.utc)
    assert f"DTSTART:{begins:%Y%m%dT%H%M%SZ}" in response.text and "Rätt 1 1-middag" in unfold(response.text)
    assert set(visitor.get(path + ".json").json()) == {"idag", "imorgon", "vecka"}
    for wrong in ("/kalender/fel.ics", "/kalender/.ics", path, path + ".txt"):
        assert visitor.get(wrong).status_code == 404
    client.post("/kopplingar/ny-lank")
    assert visitor.get(path + ".ics").status_code == 404


def test_the_secret_link_is_hidden_in_the_log(app):
    log = logging.getLogger("uvicorn.access")
    for path, shown in (("/kalender/hemlig-Nyckel_1.ics?a=1", "/kalender/…?a=1"), ("/inkop", "/inkop")):
        record = log.makeRecord(log.name, logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                                ("10.0.0.1:5", "GET", path, "1.1", 200), None)
        assert log.filter(record) and record.getMessage() == f'10.0.0.1:5 - "GET {shown} HTTP/1.1" 200'


def test_no_link_exists_before_it_is_created(client, visitor):
    assert visitor.get("/kalender/.ics").status_code == 404


def test_week_approved_before_the_calendar_existed_is_included(client, app, lager):
    prepare(client)
    make_plan(client, app)
    lager.set("plan", {**lager.value("plan"), "godkand": True})
    assert "VEVENT" in client.get(f"/kalender/{Kalender(lager).token()}.ics").text


def test_meal_times(client, lager):
    times = {"frukost": "08:00", "lunch": "11:30", "middag": "18:15"}
    assert "sparade" in client.post("/kopplingar/tider", data=times).text
    assert Kalender(lager).times()["middag"] == "18:15"
    assert client.post("/kopplingar/tider", data={**times, "lunch": "25:00"}).status_code == 422


def test_mealie_gets_recipes_and_plan(mealie, server):
    first = {**dish("1-middag", "Färsgryta"), "portioner": 3}
    second = {**dish("2-lunch", "Soppa"), "portioner": 3}
    mealie.send(week(first, second, start=date(2026, 12, 28)))
    recipe = server.recipes["recept-1"]
    assert recipe["name"] == "Färsgryta" and recipe["recipeIngredient"][0] == "500 g nötfärs"
    assert server.current() == [("2026-12-28", "dinner", "id-recept-1"), ("2026-12-29", "lunch", "id-recept-2")]
    # Egna måltider rörs inte, våra byts ut och kända recept skickas inte igen.
    server.meals[1] = {"date": "2026-12-28", "entryType": "dinner", "recipeId": "egen"}
    mealie.send(week(second | {"plats": "1-lunch"}, first | {"plats": "2-middag"}, start=date(2026, 12, 28)))
    assert server.current() == [("2026-12-28", "dinner", "egen"), ("2026-12-28", "lunch", "id-recept-2"),
                                ("2026-12-29", "dinner", "id-recept-1")]
    assert len(server.recipes) == 2


def test_recipe_deleted_in_mealie_is_sent_again(mealie, server):
    plan = week({**dish("1-middag", "Färsgryta"), "portioner": 3})
    mealie.send(plan)
    server.recipes = {"annat": {}}
    mealie.send(plan)
    assert "recept-2" in server.recipes


@pytest.mark.parametrize("status, text", [(401, "nyckeln"), (500, "fel 500")])
def test_mealie_errors_are_explained(mealie, server, status, text):
    server.status = status
    with pytest.raises(MealieFel, match=text):
        mealie.check()


def test_mealie_failure_does_not_stop_the_shopping_list(client, app, lager, server, fake, fake_ai):
    from app.ai import Ai
    from app.main import create_app
    from app.primat import Primat
    server.status = 500
    other = create_app(lager, Primat("nyckel", transport=httpx.MockTransport(fake)),
                       Ai(lager, {"OLLAMA_URL": "http://ollama"}, httpx.MockTransport(fake_ai)),
                       mealie=Mealie(lager, "http://mealie", "nyckel", httpx.MockTransport(server)), off_pause=0)
    admin = TestClient(other, cookies=client.cookies)
    prepare(admin)
    make_plan(admin, other)
    admin.post("/veckoplan/godkann")
    assert "kom inte in i Mealie" in wait(other)
    assert lager.shopping() and "500 g nötfärs" in unfold(Kalender(lager).ics())
    server.status = None
    admin.post("/kopplingar/mealie/skicka")
    assert wait(other) == "" and len(server.current()) == 2
    # Receptets länk står sist i kalenderinlägget.
    ics = unfold(Kalender(lager).ics())
    description = next(line for line in ics.split("\r\n") if line.startswith("DESCRIPTION"))
    assert "nötfärs" not in description
    path = f"/kalender/{Kalender(lager).token()}.ics"
    assert "Recept i Mealie" in unfold(admin.get(path).text)
    admin.post("/kopplingar/mealie/koppla-fran")
    text = unfold(admin.get(path).text)
    assert "Recept i Mealie" not in text and "500 g nötfärs" in text
    assert description.endswith(r"\n\nRecept i Mealie: http://mealie/g/hemma/r/recept-1")


def test_mealie_is_off_without_settings(client, mealie, lager):
    lager.set("plan", {**week(dish("1-middag", "A")), "id": "x", "godkand": True})
    assert client.post("/kopplingar/mealie/skicka").status_code == 422
    mealie.disconnect()
    assert not mealie.ready  # Gäller även när .env har värden.


def test_mealie_is_set_up_in_the_app(client, member, app, lager):
    response = client.post("/kopplingar/mealie", data={"adress": "http://127.0.0.1:1/", "nyckel": "hemlig-nyckel"})
    assert "Sparat, men" in response.text and "http://127.0.0.1:1" in response.text
    assert "hemlig-nyckel" not in response.text and "hemlig-nyckel" not in client.get("/kopplingar").text
    client.post("/kopplingar/mealie", data={"adress": "http://127.0.0.1:1", "nyckel": ""})
    assert lager.value("mealie") == {"url": "http://127.0.0.1:1", "token": "hemlig-nyckel"}
    # Nyckeln får inte följa med till en annan adress.
    assert client.post("/kopplingar/mealie", data={"adress": "http://127.0.0.1:2", "nyckel": ""}).status_code == 422
    assert member.post("/kopplingar/mealie", data={"adress": "http://x", "nyckel": "y"}).status_code == 403
    client.post("/kopplingar/mealie/koppla-fran")
    assert lager.value("mealie") == {"url": "", "token": ""}


@pytest.mark.parametrize("address", ["", "192.168.1.10:9925", "ftp://x", "http://", "http://a:b@x", "http://["])
def test_bad_mealie_address(mealie, address):
    with pytest.raises(MealieFel, match="hela adressen"):
        mealie.configure(address, "nyckel")


def test_new_mealie_starts_from_scratch(mealie, server, lager):
    mealie.send(week(dish("1-middag", "A") | {"portioner": 3}))
    mealie.configure("http://annan", "nyckel")
    assert lager.value("mealie-plan") == {} and mealie.check() == "Anna"
