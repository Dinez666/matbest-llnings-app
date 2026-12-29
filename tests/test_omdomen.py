from datetime import date, datetime, timedelta, timezone

import pytest

from app import inkop, planering
from app.primat import REGLER
from app.prisdata import Prisdata, Varusok, with_offers
from tests.conftest import dish, offer, product, wait
from tests.test_mat import plan, prepare


def titles(lager):
    return [d["titel"] for d in lager.value("plan")["ratter"]]


def approved(client, app, lager, fake_ai, *names):
    """En godkänd vecka vars måltider redan har varit."""
    prepare(client, days=str(len(names)))
    fake_ai.answers = [[dish(f"{n}-middag", name) for n, name in enumerate(names, 1)]]
    plan(client, app)
    saved = lager.value("plan")
    lager.set("plan", {**saved, "start": (date.today() - timedelta(days=len(names) + 1)).isoformat()})
    client.post("/veckoplan/godkann")
    assert wait(app) == ""


def test_chosen_dishes_are_replaced_in_one_question(client, app, lager, fake_ai):
    prepare(client, days="3")
    plan(client, app)
    before, asked = titles(lager), len(fake_ai.prompts)
    client.post("/veckoplan/valda", data={"plats": ["1-middag", "3-middag"], "gor": "byt"})
    assert wait(app) == ""
    after = titles(lager)
    assert after[1] == before[1] and after[0] != before[0] and after[2] != before[2]
    assert len(fake_ai.prompts) == asked + 1 and before[0] in fake_ai.prompts[-1]


def test_chosen_dishes_are_removed(client, member, app, lager):
    prepare(client, days="3")
    plan(client, app)
    client.post("/veckoplan/valda", data={"gor": "ta-bort"})
    assert len(titles(lager)) == 3
    assert member.post("/veckoplan/valda", data={"plats": "3-middag", "gor": "ta-bort"}).status_code == 403
    client.post("/veckoplan/godkann")
    wait(app)
    assert len(lager.value("kalender")) == 3
    # Den sista dagens rätt ska försvinna även ur kalendern när veckan godkänns igen.
    client.post("/veckoplan/valda", data={"plats": "3-middag", "gor": "ta-bort"})
    client.post("/veckoplan/godkann")
    wait(app)
    assert len(titles(lager)) == 2 and len(lager.value("kalender")) == 2
    client.post("/veckoplan/valda", data={"plats": ["1-middag", "2-middag"], "gor": "ta-bort"})
    assert lager.value("plan") is None and client.get("/").status_code == 200


def test_verdict_decides_what_comes_back(client, member, app, lager, fake_ai):
    approved(client, app, lager, fake_ai, "Fiskgratäng", "Linssoppa")
    text = member.get("/").text
    assert "Hur var maten?" in text
    member.post("/omdome", data={"titel": "Fiskgratäng", "omdome": "inte"})
    member.post("/omdome", data={"titel": "Linssoppa", "omdome": "gott"})
    assert "Hur var maten?" not in member.get("/").text
    assert [f["titel"] for f in lager.favorites()] == ["Linssoppa"]
    assert "Inte gott enligt Bo" in member.get("/recept").text

    client.post("/installningar", data={"adults": "2", "children": "0", "days": "1", "meals": "middag",
                                        "equipment": "ugn", "other_allergies": ""})
    bad = [dish("1-middag", "Krämig fiskgratäng")]
    fake_ai.answers = [bad, [dish("1-middag", "Pannkakor")]]
    assert plan(client, app) == ""
    assert "tyckte inte om" in fake_ai.prompts[-1] and titles(lager) == ["Pannkakor"]
    # Den släpps inte igenom ens på sista försöket.
    fake_ai.answers = [bad, bad, bad]
    assert "tyckte inte om" in plan(client, app)

    member.post("/omdome", data={"titel": "Fiskgratäng", "omdome": "angra", "fran": "recept"})
    fake_ai.answers = [[dish("1-middag", "Fiskgratäng nr två")]]
    assert plan(client, app) == ""


def test_future_meals_and_unknown_titles_cannot_be_rated(client, app, lager):
    prepare(client)
    plan(client, app)
    client.post("/veckoplan/godkann")
    wait(app)
    assert "Hur var maten?" not in client.get("/").text
    assert client.post("/omdome", data={"titel": titles(lager)[0], "omdome": "inte"}).status_code == 422
    assert client.post("/omdome", data={"titel": "Hittepå", "omdome": "gott"}).status_code == 422


@pytest.mark.parametrize("first, second, same", [
    ("Klassisk köttfärssås med spaghetti", "Spaghetti och köttfärssås", True),
    ("Lax med potatis", "Lax med ris", False), ("Fiskgryta", "Köttgryta", False)])
def test_same_dish(first, second, same):
    assert planering.same_dish(first, second) is same


class CountingPrimat:
    rules = REGLER

    def __init__(self, rows):
        self.rows, self.calls = rows, 0

    def offers(self, key):
        self.calls += 1
        return self.rows

    def search(self, term, key):
        self.calls += 1
        return self.rows


def days(number):
    return (datetime.now(timezone.utc) + timedelta(days=number)).isoformat()


def age(lager, number):
    with lager.db() as db:
        db.execute("UPDATE data SET sparad = ?", (days(-number),))


def test_offers_are_reused_until_the_campaigns_change(lager):
    primat = CountingPrimat([offer("A", "Ost", days(3)), offer("B", "Ost", days(3)), offer("Gammal", "Ost", days(-30))])
    prices = Prisdata(lager, lambda key: primat)
    prices.offers("x")
    age(lager, 4)
    prices.offers("x")
    assert primat.calls == 1
    age(lager, 8)
    prices.offers("x")
    assert primat.calls == 2
    lager.set("erbjudanden:x", [offer("A", "Ost", days(-1)), offer("B", "Ost", days(3))])
    age(lager, 3)
    prices.offers("x")
    assert primat.calls == 3
    prices.offers("x")
    assert primat.calls == 3
    prices.offers("x", force=True)
    assert primat.calls == 4


def test_searches_are_reused_with_current_campaign_prices(lager):
    row = {"product_id": "1", "name": "Nötfärs", "prices": {
        "regular": 99, "member": 79, "multiprice": None, "offer": {"price": 79, "valid_until": days(2)}}}
    now = datetime.now(timezone.utc)
    assert with_offers(row, {}, now)["prices"]["member"] == 79
    later = now + timedelta(days=5)
    assert with_offers(row, {}, later)["prices"] == {**row["prices"], "member": None, "multiprice": None,
                                                     "member_multiprice": None, "offer": None}
    new = {"price": 95, "member_price": None, "multi_price": 60, "multi_count": 2}
    prices = with_offers(row, {"1": new}, later)["prices"]
    assert prices["regular"] == 95 and prices["multiprice"] == {"price": 60, "quantity": 2} and prices["member"] is None

    primat = CountingPrimat([row])
    search = Varusok(lager, primat, "x")
    search("Nötfärs"), search("nötfärs")
    search.save()
    Varusok(lager, primat, "x")("nötfärs")
    assert primat.calls == 1
    saved = lager.value("sok:x")
    saved["nötfärs"]["sokt"] = days(-61)
    lager.set("sok:x", saved)
    Varusok(lager, primat, "x")("nötfärs")
    assert primat.calls == 2


@pytest.mark.parametrize("campaign, one, two", [
    ({"offer_price": 39.9, "offer_label": "39:90/st"}, 39.9, 79.8),
    ({"offer_price": 45, "offer_label": "2 för 90"}, 60, 90),
    ({"offer_price": 45, "offer_label": "2 för 90", "multi_price": 45, "multi_count": 2}, 60, 90),
    ({"offer_price": 50, "offer_label": "Medlemspris", "member_price": 50}, 50, 100),
    ({"offer_price": 70, "offer_label": "Alltid bra pris"}, 60, 120)])
def test_a_campaign_can_be_only_a_price_and_a_text(campaign, one, two):
    """Så skriver Primat ofta kampanjer i butiker där bara erbjudandena finns."""
    row, now = product("1", "Blandfärs", 60), datetime.now(timezone.utc)
    offers = {"1": {"price": 60, "member_price": None, "multi_price": None, "multi_count": None, **campaign}}
    for found in (with_offers(row, offers, now), with_offers({**row, "prices": {**row["prices"], "offer": {
            "price": campaign["offer_price"], "label": campaign["offer_label"], "valid_until": days(2)}}}, {}, now)):
        if "member_price" in campaign or "multi_price" in campaign:
            found = with_offers(row, offers, now)
        assert inkop.purchase(found, 500, "g")["price"] == one and inkop.purchase(found, 1000, "g")["price"] == two


def test_only_admins_fetch_offers_by_hand(client, member, fake):
    prepare(client)
    member.get("/erbjudanden")
    before = fake.calls.count("/prices")
    assert member.post("/erbjudanden/hamta").status_code == 403
    client.post("/erbjudanden/hamta")
    assert fake.calls.count("/prices") == before + 2
