"""Danska butiker: Prej, kvoten på 200 anrop i veckan, danska varor och danska ord i allergispärrarna."""

import re
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import allergier, allergiord, inkop, planering, prej
from app.ai import Ai
from app.forhand import COMMON, Forhand
from app.main import create_app
from app.prej import Prej, PrejError
from app.primat import Primat
from app.prisdata import SWEDEN, Prisdata, Varusok
from tests.conftest import FORM, PASSWORD, START, TestClient, dish, ingredient, wait

TOMORROW = (datetime.now(SWEDEN).date() + timedelta(days=1)).isoformat()
CATALOGUE = [("Hakket oksekød 8-12%", 400, "g", 4000, "Kød & fisk", {"is_offer": True, "offer_ends": TOMORROW}),
             ("Hakket grisekød", 400, "g", 2500, "Kød & fisk", {}),
             ("Løg", 1000, "g", 1000, "Frugt & grønt", {}),
             ("Hakkede tomater", 400, "g", 600, "Kolonial",
              {"is_offer": True, "multi_buy": {"quantity": 3, "price": 1500, "price_each": 500}}),
             ("Letmælk", 1000, "ml", 1150, "Mejeri & køl", {}), ("Shampoo", 250, "ml", 2000, "Personlig pleje", {})]


class FakePrej:
    """Svarar som Prejs egen beskrivning (openapi.json), och räknar anrop som den."""

    def __init__(self, left=200):
        self.left, self.calls, self.terms, self.status, self.weekly = left, [], [], None, True

    def price(self, number, whole=True):
        _name, quantity, unit, price, _category, extra = CATALOGUE[number]
        shared = {"chain_slug": "netto", "price": price, "unit_price": price * 1000 // quantity, "is_offer": False,
                  "offer_ends": None, "multi_buy": None, **extra}
        return shared | ({"unit": unit, "quantity": quantity, "quantity_label": f"{quantity} {unit}", "offer_starts": None,
                          "chain_gtins": [f"57000000{number:05}"], "chain_gtins_source": "chain"} if whole else {})

    def product(self, number):
        name, quantity, unit, _price, category, _extra = CATALOGUE[number]
        return {"id": number, "name": name, "brand": "Mærket", "quantity": quantity, "unit": unit,
                "category_name": category, "subcategory_name": None, "prices": [
                    {**self.price(number), "chain_slug": "meny", "price": 1}, self.price(number)]}

    def __call__(self, request):
        path, params = request.url.path.removeprefix("/v1"), request.url.params
        assert request.headers["Authorization"] == "Bearer prej_test"
        if self.status:
            return httpx.Response(self.status, json={"error": "x"})
        if self.left <= 0:
            return httpx.Response(429, json={"scope": "weekly" if self.weekly else "daily", "error": "x"})
        self.left -= 1
        self.calls.append(path)
        if path == "/products/search-batch":
            terms = params.get_list("q")
            assert 1 <= len(terms) <= 20 and params["chain"] == "netto" and params["grocery"] == "1"
            self.terms += terms
            results = [{"q": q, "total": 1, "products": [
                {"id": n, "name": c[0], "brand": "Mærket", "quantity": c[1], "unit": c[2], "chain_price": self.price(n, False)}
                for n, c in enumerate(CATALOGUE) if all(word in c[0].lower() for word in q.split())]} for q in terms]
            body = {"results": results}
        elif path == "/products/batch":
            ids = [int(i) for i in params["ids"].split(",")]
            assert len(ids) <= 500
            body = {"products": [self.product(i) for i in ids if i < len(CATALOGUE)]}
        elif path == "/offers":
            assert int(params["limit"]) <= 100
            body = {"total": 2, "offers": [
                {**self.price(n), "product_id": n, "name": CATALOGUE[n][0], "brand": None, "normal_price": normal}
                for n, normal in ((0, 5000), (3, None))]}
        else:
            body = {"chains": []}
        # Med en kvot per vecka visar huvudet för dygnet resten av veckans anrop.
        week = {"X-RateLimit-Remaining-Week": str(self.left)} if self.weekly else {}
        return httpx.Response(200, json=body, headers={"X-RateLimit-Remaining-Day": str(self.left), **week})


@pytest.fixture
def fake_prej():
    return FakePrej()


@pytest.fixture
def source(fake_prej, lager):
    return Prej("prej_test", lager, transport=httpx.MockTransport(fake_prej))


@pytest.fixture
def app(fake, fake_ai, off, lager, source):
    """Som i conftest, men med en nyckel till Prej och ingen till Primat."""
    empty = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(404)))
    return create_app(lager, Primat("", transport=httpx.MockTransport(fake)),
                      Ai(lager, {"OLLAMA_URL": "http://ollama"}, httpx.MockTransport(fake_ai)), empty, off_pause=0,
                      primat_pause=0, prej=source)


def prefetch(lager, source):
    lager.set("butik", next(s for s in prej.stores() if s["key"] == "dk:netto"))
    return Forhand(lager, lambda key: source, Prisdata(lager, lambda key: source), pause=0)


def test_rows_look_like_primats(source):
    beef = source.search("hakket oksekød", "dk:netto")[0]
    assert (beef["product_id"], beef["amount"], beef["unit"], beef["package"]) == ("0", 400, "g", "400 g")
    assert beef["gtin"] == "5700000000000"
    assert beef["prices"]["regular"] == 40 and beef["prices"]["comparison"] == {"price": 100, "unit": "kg"}
    # Sista dagen räknas med.
    until = datetime.fromisoformat(beef["prices"]["offer"]["valid_until"]).astimezone(SWEDEN)
    assert (until - timedelta(minutes=1)).date().isoformat() == TOMORROW
    tomatoes = source.search("hakkede tomater", "dk:netto")[0]
    assert inkop.purchase(tomatoes, 400, "g")["price"] == 6 and inkop.purchase(tomatoes, 1200, "g")["price"] == 15


def test_a_guessed_barcode_is_not_used(source):
    price = {**FakePrej().price(0), "chain_gtins_source": "matched"}
    assert prej._row(FakePrej().product(0), price)["gtin"] is None


def test_offers_have_categories_and_the_price_before(source, fake_prej):
    beef, tomatoes = source.offers("dk:netto")
    assert (beef["price"], beef["offer_price"], beef["category"], beef["offer_label"]) == (50, 40, "Kød & fisk", "Tilbud")
    assert (tomatoes["offer_price"], tomatoes["multi_count"], tomatoes["offer_label"]) == (5, 3, "3 for 15 kr")
    assert fake_prej.calls == ["/offers", "/products/batch"]


def test_the_evening_fills_the_price_list_within_the_quota(lager, source, fake_prej):
    ahead, today = prefetch(lager, source), [{"datum": "2999-01-01"}]
    assert ahead.status(today)["days"] == 0
    ahead.run()
    assert fake_prej.left >= prej.REGLER.reserve and fake_prej.left == source.rows_left()
    assert len(fake_prej.terms) == len(set(fake_prej.terms)) == len(COMMON["dk"])
    status = ahead.status(today)
    assert status["complete"] and status["fresh"] == len(COMMON["dk"]) and status["days"] == 1
    # Nästa kväll räcker ett enda anrop för att förnya alla priser.
    saved, then = lager.value("sok:dk:netto"), (datetime.now(timezone.utc) - timedelta(hours=23)).isoformat()
    lager.set("sok:dk:netto", {term: {**hit, "tid": then} for term, hit in saved.items()})
    fake_prej.calls.clear()
    ahead.run()
    assert fake_prej.calls == ["/products/batch"] and ahead.status(today)["complete"]


def test_a_nearly_empty_quota_is_left_for_the_family(lager, source, fake_prej):
    source.check()
    lager.set(prej.QUOTA_KEY, {**lager.value(prej.QUOTA_KEY), "kvar": 9})
    fake_prej.calls.clear()
    with pytest.raises(Exception, match="gratiskvoten hos Prej"):
        prefetch(lager, source).run()
    assert fake_prej.calls == []


def test_the_quota_is_counted_per_week_and_key(lager, source, fake_prej):
    assert source.rows_left() == 200
    source.check()
    assert source.rows_left() == 199
    fake_prej.left = 0
    for _twice in range(2):  # Andra gången frågar appen inte ens.
        with pytest.raises(PrejError, match="på måndag"):
            source.check()
        assert source.rows_left() == 0
    assert Prej("prej_annan", lager).rows_left() == 200
    monday = datetime.fromisoformat(lager.value(prej.QUOTA_KEY)["till"]).date()
    today = datetime.now(timezone.utc).date()
    assert monday.weekday() == 0 and today < monday <= today + timedelta(days=7)
    lager.set(prej.QUOTA_KEY, {**lager.value(prej.QUOTA_KEY), "till": today.isoformat()})
    assert source.rows_left() == 200


def test_a_key_with_a_daily_quota_starts_again_the_next_day(lager, source, fake_prej):
    fake_prej.weekly, fake_prej.left = False, 1
    source.check()
    tomorrow = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()
    assert lager.value(prej.QUOTA_KEY)["till"] == tomorrow and source.rows_left() == 0
    with pytest.raises(PrejError, match="i morgon"):
        source.check()


def test_the_count_from_an_older_version_is_ignored(lager, source):
    lager.set(prej.QUOTA_KEY, {"datum": datetime.now(timezone.utc).date().isoformat(), "nyckel": source._owner(), "kvar": 0})
    assert source.rows_left() == 200


def test_a_wrong_key_is_explained(source, fake_prej):
    fake_prej.status = 401
    with pytest.raises(PrejError, match="godkänner inte nyckeln"):
        source.check()


def test_new_items_are_searched_together(lager, source, fake_prej):
    search = Varusok(lager, source, "dk:netto")
    search.prepare(["Løg", "letmælk", "Hakkede tomater", "fantasivare"])
    assert fake_prej.calls == ["/products/search-batch", "/products/batch"]
    assert search("løg")[0]["name"] == "Løg" and search("fantasivare") == [] and len(fake_prej.calls) == 2


def test_from_danish_store_to_shopping_list(app, lager, fake_ai, fake_prej):
    client = TestClient(app)
    client.post("/start", data={"namn": "Anna", "losenord": PASSWORD, "igen": PASSWORD})
    client.post("/uppstart", data={"gor": "klar"})
    page = client.get("/butik?land=dk").text
    assert "Rema 1000" in page and "Netto" in page and "Bara erbjudanden" in page
    client.post("/installningar", data={**FORM, "meals": ["middag"], "days": "1", "allergens": [], "other_allergies": ""})
    client.post("/butik", data={"butik": "dk:netto"})
    assert 'Data fra <a href="https://prej.dk">Prej</a>' in client.get("/erbjudanden").text
    fake_ai.answers = [[dish("1-middag", "Kødsovs", ingredient("hakket oksekød"), ingredient("løg", 200),
                             ingredient("hakkede tomater", 1200), ingredient("rapsolie", 20, "ml", pantry=True))]]
    client.post("/veckoplan", data={"dag": [START.isoformat()], "kalla": ["arla"]})
    assert wait(app) == ""
    # Butikens erbjudanden kommer med, och danska familjer får inga recept från Arla.
    assert "Hakket oksekød 8-12%, 40 kr [Kød & fisk]" in fake_ai.prompts[-1] and len(fake_ai.prompts) == 1
    assert "Varifrån ska recepten komma" not in client.get("/").text
    before = len(fake_prej.calls)
    client.post("/veckoplan/godkann")
    assert wait(app) == "" and len(fake_prej.calls) - before == 2
    text = client.get("/inkop").text
    assert "2 × Hakket oksekød 8-12%" in text and "3 × Hakkede tomater" in text and "Ungefär 105 kr" in text
    assert "https://prej.dk" in text and "/bestall" not in text


def test_own_allergies_are_reviewed_when_the_country_changes(app, lager):
    client = TestClient(app)
    client.post("/start", data={"namn": "Anna", "losenord": PASSWORD, "igen": PASSWORD})
    client.post("/uppstart", data={"gor": "klar"})
    client.post("/installningar", data={**FORM, "other_allergies": "jordgubbar"})
    answer = client.post("/butik", data={"butik": "dk:netto"}, follow_redirects=False)
    assert answer.headers["location"] == "/installningar"
    assert "Skriv egna ord på butikens språk (Dansk)" in client.get("/installningar").text


def test_the_ai_writes_items_in_the_shops_language():
    assert "för en svensk familj och svarar på svenska.\n" in planering.system("se") and '"gul lök"' in planering.system("se")
    danish = planering.system("dk")
    assert "för en dansk familj och svarar på svenska." in danish and '"hakket oksekød"' in danish
    assert "vara och mangdtext skriver du däremot på danska" in danish


@pytest.mark.parametrize("name, allergen", [
    ("æg", "agg"), ("piskefløde", "mjolk"), ("smør", "mjolk"), ("revet ost", "mjolk"), ("letmælk", "laktos"),
    ("hvedemel", "gluten"), ("rugbrød", "gluten"), ("burgerboller", "gluten"), ("laksefilet", "fisk"), ("rejer", "kraftdjur"),
    ("jordnødder", "jordnotter"), ("hasselnødder", "notter"), ("mandler", "notter"), ("sojasovs", "soja"),
    ("sojasovs", "gluten"), ("dijonsennep", "senap"), ("knoldselleri", "selleri"), ("grøntsagsbouillon", "selleri"),
    ("blåmuslinger", "blotdjur"), ("remoulade", "agg"), ("hvidvinseddike", "sulfit"), ("tahin", "sesam"),
    ("flødeost", "mjolk"), ("frisk pasta", "agg"), ("frikadeller", "agg"), ("fiskefrikadeller", "gluten")])
def test_danish_allergens_are_stopped(name, allergen):
    assert allergier.judge(name, [allergen])[0] == "stopp"


@pytest.mark.parametrize("name, verdict", [
    ("løg", "känd"), ("hakket oksekød", "känd"), ("gulerødder", "känd"), ("hakkede tomater", "känd"), ("kokosmælk", "känd"),
    ("søde kartofler", "känd"), ("rismel", "känd"), ("muskatnød", "känd"), ("boghvede", "känd"), ("pølser", "okänd"),
    ("glutenfri pasta", "okänd"), ("fantasivare", "okänd"),
    ("karrypasta", "stopp"), ("leverpostej", "okänd"), ("skinke", "okänd")])
def test_danish_ingredients_are_judged(name, verdict):
    assert allergier.judge(name, ["mjolk", "gluten", "notter"])[0] == verdict


def test_danish_words_do_not_overlap():
    """Det som räknas som ofarligt får inte vara ett allergen, varken på svenska eller danska."""
    new = {key: re.compile(rf"\b(?:{words})\b") for key, words in allergiord.WORDS.items()}
    assert not {(w, key) for w in allergier.KNOWN for key, pattern in new.items() if pattern.search(w)}
    assert not {(w, key) for w in allergiord.KNOWN.split() for key, pattern in allergier.PATTERNS.items() if pattern.search(w)}
    assert not [w for w in allergiord.KNOWN.split() if allergier.UNSURE.search(w)]


@pytest.mark.parametrize("text, allergen", [
    ("Rør fløden i gryden.", "mjolk"), ("Pisk æggene.", "agg"), ("Drys med ost.", "mjolk"), ("Tilsæt smørret.", "mjolk"),
    ("Vend i mel.", "gluten"), ("Stir in the cream.", "mjolk"), ("Whisk the eggs.", "agg"), ("Dust with flour.", "gluten"),
    ("Visp inn fløten.", "mjolk"), ("Bland i hvetemelet.", "gluten"), ("Top with cashew nuts.", "notter"),
    ("Kom rejerne i.", "kraftdjur"), ("Melt the butter.", "laktos")])
def test_steps_are_checked_in_every_recipe_language(text, allergen):
    family = {"equipment": ["ugn"], "allergens": [allergen], "other_allergies": []}
    assert planering.rule_breaks(dish("1-middag", "Middag", ingredient("løg"), steg=[text]), family)


@pytest.mark.parametrize("text", ["Kog i kokosmælk uden æg.", "Pensl formen med olie.",
                                  "Serve with coconut milk and peanut-free sauce.",
                                  "Lad retten hvile på køl.", "Use dairy-free spread and butternut squash.", "Bygg upp i lager."])
def test_harmless_steps_pass(text):
    family = {"equipment": ["ugn"], "allergens": ["mjolk", "agg", "gluten", "jordnotter", "notter"], "other_allergies": []}
    assert not planering.rule_breaks(dish("1-middag", "Middag", ingredient("løg"), steg=[text]), family)


def test_lactose_and_gluten_free_in_danish():
    assert allergier.judge("laktosefri fløde", ["laktos"], declared=["mjolk"])[0] != "stopp"
    assert allergier.judge("laktosefri fløde", ["mjolk"])[0] == "stopp"
    assert allergier.judge("glutenfri pasta", ["gluten"])[0] == "okänd"


@pytest.mark.parametrize("term, names, best", [
    ("fløde", ["Flødeboller", "Piskefløde 38%"], "Piskefløde 38%"), ("gulerødder", ["Gulerodskage", "Gulerødder"], "Gulerødder"),
    ("kartofler", ["Kartoffelmel", "Kartofler"], "Kartofler"), ("løg", ["Hvidløg", "Løg"], "Løg"),
    ("ærter", ["Frosne ærter", "Ærter"], "Ærter")])
def test_the_right_danish_product_comes_first(term, names, best):
    rows = [prej._row({**FakePrej().product(2), "id": n, "name": name}, FakePrej().price(2)) for n, name in enumerate(names)]
    assert inkop.options(term, 400, "g", rows)[0]["name"] == best
