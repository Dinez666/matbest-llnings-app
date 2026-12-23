"""Allergivarningar på inköpslistan: Open Food Facts, bytta varor och allergier som läggs till i efterhand."""

from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.varukoll import KEEP, KEY, Varukoll
from tests.conftest import PRODUCTS, dish, ingredient, product, wait
from tests.test_mat import plan, prepare

SAFE = {"allergens_tags": [], "traces_tags": [], "ingredients_text": "Nötkött"}
MILK = {"allergens_tags": ["en:milk"], "traces_tags": [], "ingredients_text": "Nötkött, mjölk"}
FAMILY = {"allergens": ["mjolk"], "other_allergies": []}
UNCHECKED = "Allergener är inte kontrollerade"


def approved(client, app, **settings):
    prepare(client, **settings)
    plan(client, app)
    client.post("/veckoplan/godkann")
    assert wait(app) == ""


def find(lager, name):
    return next(i for i in lager.shopping() if i["name"] == name)


def test_a_swapped_product_is_checked_at_once(client, member, app, off, lager):
    off["731"], off["732"] = SAFE, MILK
    approved(client, app, allergens=["mjolk"])
    assert "Kan innehålla" not in client.get("/inkop").text
    member.post(f"/inkop/{find(lager, 'nötfärs')['id']}/byt", data={"produkt": "2"})
    assert "Kan innehålla mjölk" in member.get("/inkop").text and "Kan innehålla mjölk" in member.get("/bestall").text
    member.post(f"/inkop/{find(lager, 'nötfärs')['id']}/byt", data={"produkt": "1"})
    assert "Kan innehålla" not in member.get("/inkop").text


def test_a_staple_that_has_to_be_bought_is_checked_too(client, app, off, lager, monkeypatch):
    monkeypatch.setitem(PRODUCTS, "salt", [product("7", "Salt", 10, 1, "kg")])
    off["737"] = {"allergens_tags": [], "traces_tags": ["en:milk"]}
    approved(client, app, allergens=["mjolk"])
    client.post(f"/inkop/{find(lager, 'salt')['id']}/hemma", data={"finns": "0"})
    assert "Kan innehålla mjölk" in client.get("/inkop").text


def test_a_new_allergy_is_shown_on_the_old_list(client, member, app, lager):
    approved(client, app)
    assert "stämmer inte med allergierna" not in member.get("/inkop").text
    prepare(client, other_allergies="nötfärs")
    for path in ("/inkop", "/bestall"):
        text = member.get(path).text
        assert "Familjen undviker nötfärs" in text and "Läs" in text
    assert "stämmer inte med allergierna: nötfärs" in member.get("/inkop").text


def test_the_ai_can_name_an_allergen_that_matters_later(client, app, lager, fake_ai):
    """AI:n angav selleri när ingen var allergisk mot det."""
    prepare(client, days="1")
    fake_ai.answers = [[dish("1-middag", "Gryta", ingredient("nötfärs", allergens=["selleri"]))]]
    plan(client, app)
    client.post("/veckoplan/godkann")
    wait(app)
    prepare(client, days="1", allergens=["selleri"])
    assert "Familjen undviker selleri" in client.get("/inkop").text


def test_missing_information_is_shown_for_composite_products(client, app, off, lager, fake_ai, monkeypatch):
    monkeypatch.setitem(PRODUCTS, "falukorv", [product("4", "Falukorv", 30)])
    prepare(client, allergens=["mjolk"], days="1")
    fake_ai.answers = [[dish("1-middag", "Korv", ingredient("falukorv"), ingredient("gul lök"))]]
    plan(client, app)
    client.post("/godkann-vara", data={"vara": "falukorv"})
    client.post("/veckoplan/godkann")
    wait(app)
    # Varken löken eller korven finns i registret, men bara korven behöver en påminnelse.
    assert client.get("/inkop").text.count(UNCHECKED) == 1
    off["734"] = {"allergens_tags": [], "traces_tags": []}  # Finns, men ingen har skrivit in innehållet.
    lager.set(KEY, {})
    client.post("/veckoplan/godkann")
    wait(app)
    assert client.get("/inkop").text.count(UNCHECKED) == 1
    off["734"] = SAFE
    lager.set(KEY, {})
    client.post("/veckoplan/godkann")
    wait(app)
    assert UNCHECKED not in client.get("/inkop").text


@pytest.fixture
def server(lager):
    calls = []

    def answer(request):
        calls.append(request.url.path.rsplit("/", 1)[1])
        return answer.response
    answer.response, answer.calls = httpx.Response(200, json={"product": MILK}), calls
    answer.labels = Varukoll(lager, httpx.Client(transport=httpx.MockTransport(answer)), pause=0)
    return answer


def chosen(gtin):
    return {"name": "korv", "manual": False, "products": [{"id": "1", "name": "Korv", "gtin": gtin}]}


def test_answers_are_reused_and_renewed(server, lager):
    items = [chosen("0731"), chosen("731"), chosen(None), chosen("../x")]
    server.labels.check(items, ["mjolk"], print)
    server.labels.check(items, ["mjolk"], print)
    assert server.calls == ["731.json"]
    assert server.labels.mark([chosen("731")], FAMILY)[0]["warning"] == ["mjolk"]
    # En ny allergi behöver inget nytt uppslag.
    assert server.labels.mark([chosen("731")], {**FAMILY, "allergens": ["agg"]})[0] | {"products": 0} == {
        "name": "korv", "manual": False, "products": 0, "stops": [], "warning": [], "unchecked": False}
    old = (datetime.now(timezone.utc) - KEEP - timedelta(days=1)).isoformat()
    lager.set(KEY, {"731": {"tid": old, "allergener": []}, "731:mjolk": []})  # Det sista sparade en äldre version.
    assert server.labels.mark([chosen("731")], FAMILY)[0]["unchecked"]
    server.labels.check(items, ["mjolk"], print)
    assert len(server.calls) == 2 and set(lager.value(KEY)) == {"731"}


@pytest.mark.parametrize("response, saved", [(httpx.Response(404), True), (httpx.Response(429), False),
                                             (httpx.Response(200, text="<html>"), False), (httpx.Response(200, json=[]), False)])
def test_failed_answers_are_tried_again(server, lager, response, saved):
    server.response = response
    server.labels.check([chosen("731")], ["mjolk"], print)
    assert ("731" in lager.value(KEY, {})) is saved
    assert server.labels.mark([chosen("731")], FAMILY)[0]["unchecked"]


def test_nothing_is_looked_up_without_eu_allergies(server):
    server.labels.check([chosen("731")], ["laktos"], print)
    server.labels.check_now(chosen("731"), [])
    assert not server.calls
