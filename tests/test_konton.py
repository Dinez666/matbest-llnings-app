import re
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import konton
from app.konton import MAX_FAILURES, MAX_FROM_ADDRESS, KontoFel, Konton, hash_password
from tests.conftest import PASSWORD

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
