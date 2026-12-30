"""Recept från Arla och Köket: tolkning av sidorna, valet av källa och allergispärrarna."""

import json
import re

import httpx
import pytest

from app.ai import Ai
from app.main import create_app
from app.mealie import recipe_json
from app.primat import Primat
from app.recept import ReceptFel, Receptsajter, parse
from tests.conftest import FakeAi, ingredient, wait
from tests.test_mat import plan, prepare

ARLA = ["lokgryta", "graddgryta", "farsgryta", "biffgryta", "chokladkaka"]
KOKET = ["linsgryta", "korvgryta"]


def recipe(title, *lines, **changes):
    return {"@type": "Recipe", "name": title, "description": "Gott &amp; enkelt", "recipeYield": "4 portioner",
            "totalTime": "PT1H5M", "recipeIngredient": list(lines) or ["500 g nötfärs", "2 gula lökar"],
            "recipeInstructions": [{"@type": "HowToStep", "text": "Hacka l&ouml;ken."}, {"text": "Koka."}], **changes}


def html_page(data):
    return f'<html><script data-x="1" type="application/ld+json">{json.dumps(data)}</script></html>'


class FakeSites:
    def __init__(self):
        self.calls, self.down = [], set()
        self.recipes = {"graddgryta": recipe("Gräddgryta", "3 dl vispgrädde")}

    def __call__(self, request):
        url = str(request.url)
        self.calls.append(url)
        if request.url.host in self.down:
            return httpx.Response(403)
        if "sitemap" in url:
            base, slugs = ("https://www.arla.se/recept/", ARLA) if "arla" in url else ("https://www.koket.se/", KOKET)
            rows = "".join(f"<url><loc>{base}{slug}</loc></url>" for slug in [*slugs, "samling/x/y"])
            return httpx.Response(200, text='<?xml version="1.0" encoding="utf-8"?>'
                                            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</urlset>')
        slug = request.url.path.strip("/").split("/")[-1]
        return httpx.Response(200, text=html_page(self.recipes.get(slug, recipe(slug.capitalize()))))


class SiteAi(FakeAi):
    """Väljer recepten i den ordning de står i order, och tolkar varje rad som en känd vara."""

    def __init__(self):
        super().__init__()
        self.order, self.lose_line = [], False

    def __call__(self, request):
        body = json.loads(request.content)
        fields, prompt = body["format"]["properties"], body["messages"][1]["content"]
        if "ratter" in fields:
            return super().__call__(request)
        self.prompts.append(prompt)
        kind = next(iter(fields))
        slots = fields[kind]["items"]["properties"]["plats"]["enum"]
        if kind == "val":
            numbers = {name: int(n) for n, name in re.findall(r"^(\d+)\. (.+)$", prompt, re.MULTILINE)}
            wanted = [numbers.pop(name) for name in self.order if name in numbers] + list(numbers.values())
            answer = [{"plats": slot, "nummer": wanted[i::len(slots)]} for i, slot in enumerate(slots)]
        else:
            answer = []
            for slot, text in re.findall(r"Recept (\S+): .*?Ingredienser:\n(.*?)\nSteg:", prompt, re.DOTALL):
                rows = [{**ingredient("gul lök"), "rad": n + 1} for n in range(len(text.splitlines()))]
                answer.append({"plats": slot, "minuter": 20, "utrustning": ["ugn"], "ingredienser": rows[self.lose_line:]})
        return httpx.Response(200, json={"message": {"content": json.dumps({kind: answer})}, "done_reason": "stop"})


@pytest.fixture
def fake_ai():
    return SiteAi()


@pytest.fixture
def web():
    return FakeSites()


@pytest.fixture
def sites(lager, web):
    return Receptsajter(lager, httpx.Client(transport=httpx.MockTransport(web)), pause=0)


@pytest.fixture
def app(fake, fake_ai, lager, sites):
    return create_app(lager, Primat("nyckel", transport=httpx.MockTransport(fake)),
                      Ai(lager, {"OLLAMA_URL": "http://ollama"}, httpx.MockTransport(fake_ai)),
                      httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404))), off_pause=0, sites=sites)


def dishes(lager):
    return lager.value("plan")["ratter"]


def test_a_recipe_page_is_read():
    found = parse(html_page({"@graph": [{"@type": "WebPage"}, recipe("L&ouml;kgryta", "Till såsen:", "1 lök")]}))
    assert found["rader"] == ["1 lök"]
    assert (found["titel"], found["minuter"], found["portioner"]) == ("Lökgryta", 65, 4)
    assert found["beskrivning"] == "Gott & enkelt" and found["steg"] == ["Hacka löken.", "Koka."]
    sections = [{"@type": "HowToSection", "itemListElement": [{"text": "Ett"}, {"text": "Två"}]}]
    assert parse(html_page([recipe("X", recipeInstructions=sections)]))["steg"] == ["Ett", "Två"]


@pytest.mark.parametrize("data", [
    {"@type": "Article", "name": "Tips"}, recipe("X", recipeYield=""), recipe("X", recipeInstructions=[]),
    recipe("X", recipeIngredient=[]), recipe("X", recipeCategory=["Efterrätt"]), recipe("X", recipeYield="40 bitar")])
def test_pages_without_a_usable_recipe_are_skipped(data):
    assert parse(html_page(data)) is None


def test_list_is_saved_and_sweets_are_left_out(sites, web):
    found = {slug for _, slug in sites.candidates(["arla", "koket"], {"middag"}, set(), {("arla", "biffgryta")})}
    assert found == {"lokgryta", "graddgryta", "farsgryta", "linsgryta", "korvgryta"}
    sites.candidates(["arla", "koket"], {"middag"}, set(), set())
    assert len(web.calls) == 2


def test_one_site_down_is_enough_but_not_both(sites, web):
    web.down = {"www.arla.se"}
    assert {site for site, _ in sites.candidates(["arla", "koket"], {"middag"}, set(), set())} == {"koket"}
    with pytest.raises(ReceptFel):
        sites.candidates(["arla"], {"middag"}, set(), set())


def test_redirects_stay_on_the_site(lager):
    calls = []

    def away(request):
        calls.append(request.url.host)
        return httpx.Response(302, headers={"location": "http://192.168.1.1/admin"})

    assert Receptsajter(lager, httpx.Client(transport=httpx.MockTransport(away)), pause=0).read("arla", "x") is None
    assert calls == ["www.arla.se"]


def test_plan_from_a_site(client, app, lager, web):
    prepare(client)
    assert plan(client, app, kalla="koket") == ""
    assert {d["kalla"]["sajt"] for d in dishes(lager)} == {"Köket"} and lager.value("plan")["kallor"] == ["koket"]
    first = dishes(lager)[0]
    assert first["portioner"] == 3 and first["steg"] == ["Hacka löken.", "Koka."] and first["minuter"] == 65
    assert not any("arla" in url for url in web.calls)
    text = client.get("/ratt/1-middag").text
    assert first["kalla"]["url"] in text and "2 gula lökar" in text and "från 4 till 3 portioner" in text
    assert "skrivet av AI" not in text and "· Köket" in client.get("/").text
    assert re.search(r'value="koket" checked', client.get("/").text)
    assert first["kalla"]["url"] in recipe_json(first)["description"]


def test_ai_alone_never_visits_the_sites(client, app, lager, web):
    prepare(client)
    assert plan(client, app) == "" and not web.calls and "kalla" not in dishes(lager)[0]


def test_both_sources_share_the_week(client, app, lager):
    prepare(client)
    assert plan(client, app, kalla=["ai", "arla"]) == ""
    assert ["kalla" in d for d in dishes(lager)] == [True, False]


def test_allergy_in_the_original_stops_the_recipe(client, app, lager, fake_ai):
    """AI:n kallar allt gul lök, men originalet nämner grädde."""
    prepare(client, allergens=["mjolk"])
    fake_ai.order = ["graddgryta"]
    assert plan(client, app, kalla="arla") == ""
    assert "Gräddgryta" not in {d["titel"] for d in dishes(lager)} and all("kalla" in d for d in dishes(lager))


def test_an_own_word_stops_the_recipe_in_every_form(client, app, lager, web):
    prepare(client, other_allergies="mandel")
    web.recipes = {slug: recipe(slug.capitalize(), "600 g kycklingfilé", "1 dl mandlar") for slug in ARLA}
    web.recipes["biffgryta"] = recipe("Biffgryta", "500 g nötfärs")
    assert plan(client, app, kalla="arla") == ""
    assert {d["titel"] for d in dishes(lager) if "kalla" in d} == {"Biffgryta"}


def test_lost_ingredient_falls_back_to_ai(client, app, lager, fake_ai):
    prepare(client)
    fake_ai.lose_line = True
    assert plan(client, app, kalla="koket") == ""
    assert len(dishes(lager)) == 2 and not any("kalla" in d for d in dishes(lager))
    assert "· AI" in client.get("/").text


def test_a_replaced_dish_comes_from_the_same_source(client, app, lager):
    prepare(client)
    plan(client, app, kalla="arla")
    before = dishes(lager)[0]["titel"]
    client.post("/ratt/1-middag/byt")
    assert wait(app) == ""
    after = dishes(lager)[0]
    assert after["titel"] != before and after["kalla"]["sajt"] == "Arla"


def test_disliked_recipe_is_not_fetched_again(client, app, lager, fake_ai):
    prepare(client)
    lager.set_verdict({"titel": "Linsgryta"}, False, "Anna")
    fake_ai.order = ["linsgryta"]
    assert plan(client, app, kalla="koket") == ""
    assert "Linsgryta" not in {d["titel"] for d in dishes(lager)}


def test_site_failure_is_explained(client, app, web):
    prepare(client)
    web.down = {"www.arla.se"}
    assert "Arla" in plan(client, app, kalla="arla")
