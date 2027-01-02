import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import konton
from app.ai import Ai
from app.konton import MAX_FAILURES, MAX_FROM_ADDRESS, KontoFel, Konton, hash_password
from app.lager import Lager
from app.main import create_app
from app.primat import Primat
from tests.conftest import FORM, PASSWORD, wait
from tests.test_mat import plan, prepare

OPEN = {("GET", "/start"), ("POST", "/start"), ("GET", "/logga-in"), ("POST", "/logga-in"), ("GET", "/halsa"),
        ("GET", "/kalender/{name}")}  # Kalendern skyddas av en hemlig nyckel, se test_kopplingar.py.
MEMBER = {("GET", "/"), ("GET", "/mer"), ("GET", "/losenord"), ("POST", "/losenord"), ("POST", "/logga-ut"),
          ("GET", "/erbjudanden"), ("GET", "/ratt/{slot}"), ("GET", "/maltid/{day}/{meal}"),
          ("POST", "/ratt/{slot}/favorit"), ("GET", "/recept"),
          ("GET", "/recept/{favorite_id}"), ("POST", "/recept/{favorite_id}/ta-bort"), ("GET", "/inkop"),
          ("GET", "/inkop/klara"), ("GET", "/jobb"), ("GET", "/bestall"), ("POST", "/inkop/lagg-till"),
          ("POST", "/inkop/{item_id}/klar"),
          ("POST", "/inkop/{item_id}/ta-bort"), ("POST", "/inkop/{item_id}/byt"), ("POST", "/omdome"),
          ("POST", "/inkop/{item_id}/hemma"), ("POST", "/inkop/{item_id}/extra"), ("GET", "/skafferi"),
          ("POST", "/skafferi"), ("POST", "/skafferi/slut"),
          ("POST", "/skafferi/mangd"), ("POST", "/inkop/homeassistant"),
          ("POST", "/inkop/alla-klara"), ("GET", "/skafferi/ny"), ("POST", "/skafferi/ny"), ("GET", "/skafferi/skanna"),
          ("POST", "/skafferi/rest"), ("POST", "/skafferi/alltid"), ("GET", "/maltid/{day}/{meal}/laga"),
          ("POST", "/maltid/{day}/{meal}/lagat"), ("GET", "/recept/{favorite_id}/laga"), ("GET", "/listor"),
          ("POST", "/listor"), ("POST", "/listor/{list_id}/handla"), ("POST", "/listor/{list_id}/ta-bort"),
          ("GET", "/kostnad"), ("POST", "/kostnad"), ("POST", "/kostnad/{purchase_id}/ta-bort"),
          ("GET", "/kostnad/vara"), ("POST", "/kostnad/slangt/{waste_id}/ta-bort"), ("POST", "/skafferi/gor"),
          ("POST", "/skafferi/slangt"), ("GET", "/matlador"), ("POST", "/matlador"), ("POST", "/matlador/{box_id}/portion"),
          ("POST", "/matlador/{box_id}/uppaten"), ("POST", "/matlador/{box_id}/slangd")}

# Det enda som en familjeadministratör inte når: kopplingarna, nycklarna, AI:n och guiden som går igenom dem.
ADMIN_ONLY = {("GET", "/kopplingar"), ("POST", "/kopplingar/tider"), ("POST", "/kopplingar/ny-lank"),
              ("POST", "/kopplingar/mealie"), ("POST", "/kopplingar/mealie/koppla-fran"), ("POST", "/kopplingar/mealie/skicka"),
              ("POST", "/kopplingar/homeassistant"), ("POST", "/kopplingar/homeassistant/koppla-fran"),
              ("POST", "/kopplingar/notiser"), ("POST", "/kopplingar/notiser/prova"),
              ("POST", "/kopplingar/notiser/koppla-fran"), ("GET", "/nycklar"), ("POST", "/nycklar"), ("GET", "/ai"),
              ("POST", "/ai"), ("POST", "/ai/prova"), ("POST", "/uppstart")}


def routes(app):
    return {(method, route.path) for route in app.routes for method in getattr(route, "methods", None) or ()
            if method in ("GET", "POST")}


def call(client, method, path):
    return client.request(method, re.sub(r"\{.*?\}", "1", path), follow_redirects=False)


def test_everything_requires_login(app, client, visitor):
    assert len(routes(app)) > 50  # Annars missar testet sidor.
    for method, path in routes(app) - OPEN:
        response = call(visitor, method, path)
        assert (response.status_code, response.headers.get("location")) == (303, "/logga-in"), (method, path)


def test_members_only_reach_their_pages(app, member):
    admin_only = routes(app) - OPEN - MEMBER
    assert ("POST", "/anvandare") in admin_only and ("POST", "/veckoplan") in admin_only
    for method, path in admin_only:
        assert call(member, method, path).status_code == 403, (method, path)
    for method, path in MEMBER - {("POST", "/logga-ut")}:
        assert call(member, method, path).status_code != 403, (method, path)


def test_family_admins_reach_everything_but_links_keys_and_ai(app, family_admin):
    assert ADMIN_ONLY < routes(app)
    for method, path in routes(app) - OPEN - {("POST", "/logga-ut")}:
        assert (call(family_admin, method, path).status_code == 403) == ((method, path) in ADMIN_ONLY), (method, path)


def test_family_admins_only_see_links_they_can_open(client, family_admin):
    client.post("/uppstart", data={"gor": "starta"})  # Guiden är administratörens och får inte dyka upp här.
    paths = ("/", "/mer", "/installningar", "/butik", "/recept/mealie", "/matlador")
    pages = {path: family_admin.get(path).text for path in paths}
    for path, text in pages.items():
        assert not re.search(r'(href|action)="/(ai|nycklar|kopplingar|uppstart)\b', text), path
    assert "Familjeadministratör" in pages["/mer"] and 'href="/installningar"' in pages["/mer"]
    saved = family_admin.post("/installningar", data={**FORM, "other_allergies": "kiwi"}, follow_redirects=False)
    assert saved.headers["location"] == "/"


def test_family_admin_is_told_who_fills_in_missing_keys(family_admin, lager):
    phone = TestClient(create_app(lager, Primat(""), Ai(lager, {})), cookies=family_admin.cookies)
    text = phone.get("/").text
    assert "En administratör behöver fylla i nycklarna" in text and "/nycklar" not in text


def test_family_admin_plans_changes_and_approves_the_week(app, client, family_admin, lager):
    prepare(client)
    assert 'action="/veckoplan"' in family_admin.get("/").text
    assert plan(family_admin, app) == ""
    before = lager.value("plan")["ratter"][0]
    family_admin.post(f"/ratt/{before['plats']}/byt")
    assert wait(app) == ""
    after = next(d for d in lager.value("plan")["ratter"] if d["plats"] == before["plats"])
    assert after["titel"] != before["titel"]
    family_admin.post("/veckoplan/godkann")
    assert wait(app) == ""
    assert lager.value("plan")["godkand"] and lager.shopping()


def test_family_admin_cannot_touch_administrators_or_become_one(app, family_admin, lager):
    accounts = Konton(lager)
    ids = {u["namn"]: u["id"] for u in accounts.all()}
    before = accounts.all()
    for data in ({"gor": "roll", "id": ids["Cia"], "roll": "admin"}, {"gor": "roll", "id": ids["Anna"], "roll": "medlem"},
                 {"gor": "losenord", "id": ids["Anna"], "losenord": "nytt-losenord"}, {"gor": "ta-bort", "id": ids["Anna"]},
                 {"gor": "skapa", "namn": "Dan", "losenord": PASSWORD, "roll": "admin"}):
        assert family_admin.post("/anvandare", data=data).status_code == 422, data
    assert accounts.all() == before and accounts.login("Anna", PASSWORD, "x")
    text = family_admin.get("/anvandare").text
    assert "Anna" in text and 'value="admin"' not in text


def test_family_admin_manages_the_other_accounts(family_admin, lager):
    accounts = Konton(lager)
    family_admin.post("/anvandare", data={"gor": "skapa", "namn": "Dan", "losenord": PASSWORD, "roll": "medlem"})
    dan = next(u["id"] for u in accounts.all() if u["namn"] == "Dan")
    family_admin.post("/anvandare", data={"gor": "roll", "id": dan, "roll": "familjeadmin"})
    assert next(u["roll"] for u in accounts.all() if u["id"] == dan) == "familjeadmin"
    family_admin.post("/anvandare", data={"gor": "losenord", "id": dan, "losenord": "nytt-losenord"})
    assert accounts.login("Dan", "nytt-losenord", "x")
    family_admin.post("/anvandare", data={"gor": "ta-bort", "id": dan})
    assert "Dan" not in [u["namn"] for u in accounts.all()]


def test_accounts_from_an_older_version_stay_logged_in_and_can_get_the_new_role(tmp_path):
    path = tmp_path / "gammal.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE anvandare (
                id INTEGER PRIMARY KEY, namn TEXT NOT NULL UNIQUE COLLATE NOCASE, losenord TEXT NOT NULL,
                roll TEXT NOT NULL CHECK (roll IN ('admin', 'medlem')));
            CREATE TABLE sessioner (
                nyckel TEXT PRIMARY KEY, anvandare INTEGER NOT NULL REFERENCES anvandare (id) ON DELETE CASCADE,
                slutar TEXT NOT NULL);""")
        db.executemany("INSERT INTO anvandare VALUES (?, ?, ?, ?)",
                       [(3, "Anna", hash_password(PASSWORD), "admin"), (7, "Bo", hash_password(PASSWORD), "medlem")])
        db.execute("INSERT INTO sessioner VALUES (?, 7, '2999-01-01T00:00:00+00:00')", (konton._token_key("bos nyckel"),))
        db.commit()
    for _start in range(2):  # Andra starten ska inte ändra något.
        lager = Lager(path)
        accounts = Konton(lager)
        assert [(u["id"], u["namn"], u["roll"]) for u in accounts.all()] == [(3, "Anna", "admin"), (7, "Bo", "medlem")]
        assert accounts.user("bos nyckel")["namn"] == "Bo"
    accounts.set_role(7, "familjeadmin")
    assert accounts.user("bos nyckel")["roll"] == "familjeadmin"
    with lager.db() as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    accounts.delete(7)
    assert accounts.user("bos nyckel") is None


def test_first_account_becomes_admin_and_start_closes(visitor, app, lager):
    assert "Skapa först ditt konto" in visitor.get("/").text
    visitor.post("/start", data={"namn": "Anna", "losenord": PASSWORD, "igen": PASSWORD})
    assert Konton(lager).all()[0]["roll"] == "admin"
    other = TestClient(app)
    assert "redan ett konto" in other.post("/start", data={"namn": "Tjuv", "losenord": PASSWORD, "igen": PASSWORD}).text
    assert len(Konton(lager).all()) == 1


def test_cookie_is_protected_and_password_is_hashed(visitor, lager):
    response = visitor.post("/start", data={"namn": "Anna", "losenord": PASSWORD, "igen": PASSWORD}, follow_redirects=False)
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    with lager.db() as db:
        dump = "\n".join(db.iterdump())
    assert PASSWORD not in dump and visitor.cookies["matapp"] not in dump


def test_wrong_password_locks_after_five_tries(client, visitor):
    for _ in range(MAX_FAILURES):
        assert visitor.post("/logga-in", data={"namn": "Anna", "losenord": "fel"}).status_code == 401
    text = visitor.post("/logga-in", data={"namn": "Anna", "losenord": PASSWORD}).text
    assert "För många försök" in text


def test_many_names_from_the_same_address_are_locked_too(client, app):
    phone = TestClient(app)
    for number in range(MAX_FROM_ADDRESS):
        assert "Fel namn" in phone.post("/logga-in", data={"namn": f"Namn {number}", "losenord": "fel"}).text
    assert "För många försök" in phone.post("/logga-in", data={"namn": "Anna", "losenord": PASSWORD}).text
    assert TestClient(app, client=("10.0.0.9", 1)).post("/logga-in", data={"namn": "Anna", "losenord": PASSWORD}).url.path == "/"
    assert client.get("/mer").status_code == 200  # Den som redan är inloggad märker inget.


def test_only_a_few_passwords_are_checked_at_once(lager, monkeypatch):
    """Varje uträkning tar 32 MB, så antalet samtidiga försök får inte bestämma hur mycket minne som går åt."""
    accounts, active, highest, real = Konton(lager), [], [], konton.hashlib.scrypt

    def slow(*args, **options):
        active.append(1)
        highest.append(len(active))
        time.sleep(0.02)
        active.pop()
        return real(*args, **{**options, "n": 2})

    monkeypatch.setattr(konton.hashlib, "scrypt", slow)

    def attempt(number):
        with pytest.raises(KontoFel, match="Fel namn"):
            accounts.login("Ingen", "fel", f"adress {number}")

    with ThreadPoolExecutor(20) as pool:
        list(pool.map(attempt, range(20)))
    assert max(highest) == 2 and len(highest) == 20


def test_a_busy_app_asks_to_try_again(client, visitor, monkeypatch):
    monkeypatch.setattr(konton, "PATIENCE", 0.01)
    with konton.AT_ONCE, konton.AT_ONCE:
        response = visitor.post("/logga-in", data={"namn": "Anna", "losenord": PASSWORD})
    assert response.status_code == 401 and "Många försöker logga in" in response.text
    assert visitor.post("/logga-in", data={"namn": "Anna", "losenord": PASSWORD}).url.path == "/"


def test_start_costs_nothing_when_there_is_an_account(client, visitor, monkeypatch):
    monkeypatch.setattr(konton, "_scrypt", None)
    text = visitor.post("/start", data={"namn": "Tjuv", "losenord": PASSWORD, "igen": PASSWORD}).text
    assert "redan ett konto" in text


def test_logout_and_password_change_end_sessions(app, client, lager):
    phone = TestClient(app)
    phone.post("/logga-in", data={"namn": "anna", "losenord": PASSWORD})
    assert phone.get("/mer", follow_redirects=False).status_code == 200
    assert "bytt" in client.post("/losenord", data={"nuvarande": PASSWORD, "nytt": "nytt-losenord"}).text
    assert phone.get("/mer", follow_redirects=False).status_code == 303
    token = client.cookies["matapp"]
    client.post("/logga-ut")
    assert Konton(lager).user(token) is None


def test_there_is_always_an_admin(client, lager):
    accounts = Konton(lager)
    anna = accounts.all()[0]["id"]
    with pytest.raises(KontoFel):
        accounts.delete(anna)
    assert client.post("/anvandare", data={"gor": "roll", "id": anna, "roll": "medlem"}).status_code == 422
    assert accounts.all()[0]["roll"] == "admin"


def test_names_ignore_case_in_swedish_too(app, lager):
    accounts = Konton(lager)
    accounts.create("Åsa Öberg", PASSWORD, "admin")
    phone = TestClient(app)
    for name in ("åsa öberg", "ÅSA  ÖBERG", "A\u030asa O\u0308berg"):  # Det sista är å och ö skrivna som två tecken.
        assert phone.post("/logga-in", data={"namn": name, "losenord": PASSWORD}, follow_redirects=False).status_code == 303
    with pytest.raises(KontoFel, match="upptaget"):
        accounts.create("åsa öberg", PASSWORD, "medlem")
    for name in ("Örjan", "ärla", "Zoe"):
        accounts.create(name, PASSWORD, "medlem")
    assert [u["namn"] for u in accounts.all()] == ["Zoe", "Åsa Öberg", "ärla", "Örjan"]


def test_twin_names_from_an_older_version_can_both_log_in(lager):
    accounts = Konton(lager)
    accounts.create("Åsa", PASSWORD, "admin")
    with lager.db() as db:
        db.execute("INSERT INTO anvandare (namn, losenord, roll) VALUES ('åsa', ?, 'medlem')", (hash_password("annat-ord"),))
    assert accounts.login("Åsa", PASSWORD, "x") and accounts.login("åsa", "annat-ord", "x")


def test_admin_manages_users(client, app, lager):
    client.post("/anvandare", data={"gor": "skapa", "namn": "Bo", "losenord": PASSWORD, "roll": "medlem"})
    bo = next(u for u in Konton(lager).all() if u["namn"] == "Bo")
    phone = TestClient(app)
    phone.post("/logga-in", data={"namn": "Bo", "losenord": PASSWORD})
    client.post("/anvandare", data={"gor": "roll", "id": bo["id"], "roll": "admin"})
    assert phone.get("/anvandare").status_code == 200
    client.post("/anvandare", data={"gor": "ta-bort", "id": bo["id"]})
    assert phone.get("/mer", follow_redirects=False).status_code == 303
