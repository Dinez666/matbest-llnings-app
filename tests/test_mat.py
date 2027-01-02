"""Allergispärrar, val av varor och hela vägen från förslag till inköpslista."""

import re
from datetime import timedelta

import pytest

from app import allergier, inkop, installningar, planering
from app.ai import Ai, OgiltigtSvar
from tests.conftest import START, dish, ingredient, product, wait
from tests.test_app import FORM, choose

FAMILY = {"equipment": ["ugn"], "allergens": [], "other_allergies": [], "adults": 2, "children": 1,
          "meals": ["middag"], "days": 2}


def prepare(client, **changes):
    choose(client)
    client.post("/installningar", data={"adults": "2", "children": "1", "days": "2", "meals": ["middag"],
                                        "equipment": ["ugn"], **changes})


def plan(client, app, **form):
    """Planerar så många dagar som familjen brukar, om inte dag anger vilka."""
    days = int(re.search(r'name="days" value="(\d)" checked', client.get("/installningar").text)[1])
    dates = [(START + timedelta(days=n)).isoformat() for n in range(days)]
    client.post("/veckoplan", data={"dag": dates, **form})
    return wait(app)


@pytest.mark.parametrize("name, allergen", [
    ("ägg", "agg"), ("vispgrädde", "mjolk"), ("västerbottensost", "mjolk"), ("vetemjöl", "gluten"),
    ("spaghetti", "gluten"), ("laxfilé", "fisk"), ("räkor", "kraftdjur"), ("jordnötssmör", "jordnotter"),
    ("cashewnötter", "notter"), ("sojasås", "soja"), ("dijonsenap", "senap"), ("rotselleri", "selleri")])
def test_allergens_are_stopped(name, allergen):
    assert allergier.judge(name, [allergen]) == ("stopp", [allergen])


@pytest.mark.parametrize("name, verdict", [("falukorv", "okänd"), ("tacokrydda", "okänd"), ("glutenfri pasta", "okänd"),
                                           ("fantasivara", "okänd"), ("gul lök", "känd"), ("nötfärs", "känd"),
                                           ("krossade tomater", "känd"), ("kokosmjölk", "känd")])
def test_unknown_ingredients_need_a_human(name, verdict):
    assert allergier.judge(name, ["mjolk", "gluten"])[0] == verdict


@pytest.mark.parametrize("name, allergen, verdict", [
    ("fiskpinnar", "gluten", "stopp"), ("torskpanetter", "gluten", "stopp"), ("räkost", "mjolk", "stopp"),
    ("tortellini", "mjolk", "stopp"), ("ravioli", "agg", "stopp"), ("färsk pasta", "agg", "stopp"),
    ("majonnäs", "senap", "stopp"), ("nutella", "mjolk", "stopp"), ("surimi", "agg", "stopp"),
    ("senapssill", "fisk", "stopp"), ("gravlax", "fisk", "stopp"), ("räksallad", "kraftdjur", "stopp"),
    ("pannkakor", "gluten", "okänd"), ("laxpudding", "agg", "okänd"), ("aioli", "senap", "okänd"),
    ("naan", "mjolk", "okänd"), ("lasagneplattor", "agg", "okänd"), ("nutella", "soja", "okänd"),
    ("lax", "mjolk", "känd"), ("spaghetti", "agg", "känd"), ("vispgrädde", "agg", "känd"), ("räkor", "fisk", "känd")])
def test_a_word_from_another_allergen_is_not_enough(name, allergen, verdict):
    """Fiskpinnar är fisk, men en familj som inte tål gluten måste ändå skyddas."""
    assert allergier.judge(name, [allergen])[0] == verdict


def test_every_raw_allergen_is_covered_by_its_own_list():
    """Annars skulle varan räknas som känd även för den som är allergisk mot den."""
    assert not [word for word in allergier.RAW if not any(p.search(word) for p in allergier.PATTERNS.values())]


def test_no_form_of_a_raw_allergen_is_let_through():
    """Mandlarna är lika farliga som mandel för den som inte tål nötter."""
    endings = ("", "n", "en", "et", "na", "arna", "orna", "erna", "ar", "or", "er", "a", "s", "erne", "ene", "ne", "e")
    missed = {(word, key) for raw in allergier.RAW for key, pattern in allergier.PATTERNS.items() if pattern.search(raw)
              for base in (raw, allergier._stem(raw)) for word in (base + ending for ending in endings)
              if allergier.judge(word, [key])[0] == "känd"}
    assert not missed


@pytest.mark.parametrize("own, name", [
    ("mandel", "mandlar"), ("mandlar", "mandel"), ("mandel", "mandler"), ("morot", "morötter"), ("morötter", "morot"),
    ("gulerod", "gulerødder"), ("kartoffel", "kartofler"), ("hasselnötter", "hasselnöt"), ("dadel", "dadlar"),
    ("tryffel", "tryfflar"), ("hummer", "humrar"), ("gås", "gäss"), ("äpple", "äppelmos"), ("lök", "vitlökspulver"),
    ("ris", "jasminris"), ("ris", "råris"), ("röd paprika", "röda paprikor"),
    ("öl", "lättöl"), ("Kiwi", "kiwin"), ("svamp", "champinjoner"), ("citrusfrukter", "limejuice"), ("baljväxter", "kikärtor"),
    ("kokosnöt", "kokosmjölk"), ("räkor", "scampi"), ("griskött", "fläskfilé"), ("tomat", "passata"), ("majs", "maizena"),
    ("cashewnötter", "cashew"), ("pistagenötter", "pistascher")])
def test_own_words_are_found_in_every_form(own, name):
    """Annars går varan igenom som känd, utan att någon får frågan."""
    assert allergier.judge(name, [], [own]) == ("stopp", [own])


@pytest.mark.parametrize("own, text", [
    ("ris", "Stek krispigt på en frisk gris."), ("öl", "Mjölk och vetemjöl."), ("ål", "Blomkål i en skål."),
    ("ost", "Rosta brödet."), ("ärtor", "Hjärtligt välkomna."), ("griskött", "Lammkotletter."),
    ("röd paprika", "Grön paprika."), ("!", "Klart!")])
def test_own_words_are_not_found_inside_others(own, text):
    assert not allergier.contains(text, [], [own])


def test_with_or_without_still_mentions_it():
    assert allergier.contains("Toppa med eller utan jordnötter.", ["jordnotter"]) == ["jordnotter"]
    assert not allergier.contains("Toppa utan jordnötter.", ["jordnotter"])


@pytest.mark.parametrize("name, verdict", [
    ("räkor", "okänd"), ("krabba", "okänd"), ("rejer", "okänd"), ("kokosflingor", "okänd"), ("russin", "stopp"),
    ("torsk", "känd")])
def test_what_may_be_preserved_with_sulphite_needs_a_human(name, verdict):
    assert allergier.judge(name, ["sulfit"])[0] == verdict


def test_lactose_free_is_enough_for_lactose_but_not_for_milk():
    assert allergier.judge("grädde", ["laktos"]) == ("stopp", ["laktos"])
    assert allergier.judge("laktosfri grädde", ["laktos"], declared=["mjolk"])[0] != "stopp"
    assert allergier.judge("laktosfri grädde", ["mjolk"])[0] == "stopp"
    cream = dish("1-middag", "Gräddig gryta", ingredient("laktosfri grädde", allergens=["mjolk"]), steg=["Häll i grädden."])
    assert not planering.rule_breaks(cream, {**FAMILY, "allergens": ["laktos"]})
    assert planering.rule_breaks(cream, {**FAMILY, "allergens": ["mjolk"]})


def test_gluten_free_pasta_does_not_hide_wheat_flour_in_the_steps():
    family = {**FAMILY, "allergens": ["gluten"]}
    pasta = dish("1-middag", "Krämig pasta", ingredient("glutenfri pasta"), steg=["Koka pastan.", "Servera med bovete."])
    assert not planering.rule_breaks(pasta, family)
    assert planering.rule_breaks({**pasta, "steg": ["Koka pastan.", "Red såsen med 2 msk vetemjöl."]}, family)


@pytest.mark.parametrize("words, allergens, other", [
    ("gluten", ["gluten"], []), ("Celiaki, kiwi", ["gluten"], ["kiwi"]), ("laktosintolerant", ["laktos"], []),
    ("Skaldjur", ["kraftdjur", "blotdjur"], []), ("jordnötter, nötter", ["jordnotter", "notter"], []),
    ("mjölkprotein", ["mjolk"], []), ("mjölkchoklad", [], ["mjölkchoklad"]),
    ("komjölksproteinallergi", ["mjolk"], []), ("Komjölksallergi", ["mjolk"], []), ("mjölkfritt", ["mjolk"], []),
    ("nötallergi", ["notter"], []), ("nötkött", [], ["nötkött"]), ("hönsägg", ["agg"], []), ("komælkeallergi", ["mjolk"], []),
    ("svaveldioxid och sulfit", ["sulfit"], []), ("milk protein allergy", ["mjolk"], []),
    # Flera saker i samma fält.
    ("mjölk och ägg", ["agg", "mjolk"], []), ("gluten & laktos", ["gluten", "laktos"], []),
    ("ägg/soja; lök.", ["agg", "soja"], ["lök"]), ("allergisk mot nötter eller kiwi", ["notter"], ["kiwi"]),
    ("inga räkor", [], ["räkor"]),
    # Annars letar appen efter hela ordet, och det står aldrig i ett recept.
    ("kiwiallergi, Kiwi", [], ["kiwi"]), ("morotsallergi", [], ["morot"]), ("citrusallergi", [], ["citrus"]),
    ("kiwi utan skal", [], ["kiwi utan skal"])])
def test_allergies_written_as_text_get_the_whole_check(client, lager, words, allergens, other):
    prepare(client, other_allergies=words)
    saved = lager.value("installningar")
    assert (saved["allergens"], saved["other_allergies"]) == (allergens, other)


def test_a_word_the_app_does_not_know_is_pointed_out(client):
    """Ett felstavat ord hittas aldrig i recepten, och det märks inte förrän någon har ätit."""
    prepare(client)
    form = {**FORM, "allergens": []}
    page = client.post("/installningar", data={**form, "other_allergies": "kiwi, mjök"})
    assert "Appen känner inte igen det här: mjök." in page.text and "Sparat." in page.text
    assert "mjök." in client.get("/installningar").text
    # Nästa gång är ordet redan påpekat, och vanliga råvaror behöver ingen varning.
    for words in ("kiwi, mjök", "kiwi, röd paprika, griskött, choklad"):
        assert client.post("/installningar", data={**form, "other_allergies": words}).url.path == "/", words


def test_an_allergy_saved_as_text_stops_the_dish_after_the_update(client, app, fake_ai, lager):
    """Den som skrev så här innan appen förstod det ska inte behöva spara om."""
    prepare(client, days="1")
    lager.set("installningar", {**lager.value("installningar"), "other_allergies": ["mjölk och ägg", "komjölksallergi"]})
    family = installningar.load(lager)
    assert (family["allergens"], family["other_allergies"]) == (["agg", "mjolk"], [])
    fake_ai.answers = [[dish("1-middag", "Gratäng", ingredient("vispgrädde", 3, "ml"))]] * 3
    assert "vispgrädde (mjölk)" in plan(client, app)


def test_text_saved_by_an_older_version_is_understood(client, app, lager):
    prepare(client)
    lager.set("installningar", {**lager.value("installningar"), "other_allergies": ["gluten"]})
    plan(client, app)
    lager.set("plan", {**lager.value("plan"), "ratter": [dish("1-middag", "Sås", ingredient("vetemjöl"))]})
    assert "vetemjöl (gluten)" in client.get("/").text


def test_the_ai_is_told_how_to_write_lactose_free():
    prompt = planering.build_prompt({**FAMILY, "allergens": ["laktos"]}, ["1-middag"], [], [], [], "", [])
    assert "Familjen undviker helt: Laktos. Laktosfria varor går bra" in prompt
    assert "laktos" not in str(planering.schema(["1-middag"], ["ugn"]))


def test_ai_and_family_words_can_stop_an_ingredient():
    assert allergier.judge("nötfärs", ["mjolk"], declared=["mjolk"])[0] == "stopp"
    assert allergier.judge("kiwi", [], ["Kiwi"])[0] == "stopp"


@pytest.mark.parametrize("change", [
    {"steg": ["Rör ner grädden."]}, {"titel": "Gratäng med ost"}, {"beskrivning": "Servera med smör."},
    {"utrustning": ["fritos"]}])
def test_rules_cover_text_and_equipment(change):
    assert planering.rule_breaks(dish("1-middag", "Rätt", **change), {**FAMILY, "allergens": ["mjolk"]})


def test_rejected_dishes_are_asked_for_again(lager, fake_ai):
    import httpx
    ai = Ai(lager, {"OLLAMA_URL": "http://x"}, httpx.MockTransport(fake_ai))
    fake_ai.answers = [[dish("1-middag", "Ostgratäng", ingredient("ost")), dish("2-middag", "Färsrätt")],
                       [dish("1-middag", "Lökrätt", ingredient("gul lök"))]]
    family = {**FAMILY, "allergens": ["mjolk"]}
    dishes = planering.suggest(ai, family, planering.slots_for(family, [1, 2])[0], [], ["Gammal rätt"], [])
    assert [d["titel"] for d in dishes] == ["Lökrätt", "Färsrätt"] and dishes[0]["portioner"] == 3
    assert "underkändes" in fake_ai.prompts[1] and "2-middag" not in fake_ai.prompts[1].split(".")[0]
    fake_ai.answers = [[dish("1-middag", "Ost", ingredient("ost"))]] * 3
    with pytest.raises(OgiltigtSvar):
        planering.suggest(ai, family, ["1-middag"], [], [], [])


@pytest.mark.parametrize("term, names, best", [
    ("grädde", ["Vispgrädde", "Gräddost"], "Vispgrädde"),
    ("korv", ["Korvbröd", "Falukorv"], "Falukorv"),
    ("bananer", ["Bananschalottenlök", "Banan Klass 1"], "Banan Klass 1"),
    ("lax", ["Laxburgare", "Laxfilé"], "Laxfilé"),
    ("pasta", ["Pasta Glutenfri", "Pasta Penne"], "Pasta Penne"),
    ("glutenfri pasta", ["Pasta Penne", "Pasta Glutenfri"], "Pasta Glutenfri"),
    ("mjölk", ["Mjölkdryck Laktosfri", "Mellanmjölk 1,5%"], "Mellanmjölk 1,5%"),
])
def test_the_right_product_comes_first(term, names, best):
    rows = [product(str(i), name, 20) for i, name in enumerate(names)]
    assert inkop.options(term, 400, "g", rows)[0]["name"] == best


def test_whole_packages_and_multibuy():
    row = product("1", "Pasta", 20, multiprice={"price": 15, "quantity": 2})
    assert inkop.purchase(row, 400, "g")["price"] == 20
    two = inkop.purchase(row, 900, "g")
    assert (two["count"], two["price"], two["sure"]) == (2, 30, True)
    assert inkop.purchase(row, 3, "st")["sure"] is False
    assert inkop.purchase(product("1", "Lök", 15, 1, "kg"), 1500, "g")["count"] == 2


def test_allergenic_products_are_left_out():
    rows = [product("1", "Köttbullar med mjölk", 20), product("2", "Köttbullar", 30)]
    assert [o["id"] for o in inkop.options("köttbullar", 400, "g", rows, ["mjolk"])] == ["2"]


def test_from_plan_to_shopping_list(client, member, app, fake, fake_ai):
    prepare(client)
    assert plan(client, app, onskemal="gärna soppa") == ""
    assert "gärna soppa" in fake_ai.prompts[0] and "Falukorv" in fake_ai.prompts[0]
    assert "Anna" not in fake_ai.prompts[0]
    text = member.get("/").text
    assert f"Måndag {START.day}/{START.month}" in text and "Rätt 1 1-middag" in text and "Godkänn och skapa" not in text
    assert "500 g" in member.get("/ratt/1-middag").text
    client.post("/veckoplan/godkann")
    assert wait(app) == ""
    text = member.get("/inkop").text
    # 1 kg nötfärs blir två förpackningar och 400 g lök en: 120 + 15.
    assert "2 × Nötfärs 12%" in text and "135 kr" in text and "Har ni det här hemma?" in text
    assert fake.terms == ["nötfärs", "gul lök"]
    client.post("/veckoplan/godkann")
    wait(app)
    assert len(fake.terms) == 2


def test_members_share_the_list(client, member, app, lager):
    prepare(client)
    plan(client, app)
    client.post("/veckoplan/godkann")
    wait(app)
    member.post("/inkop/lagg-till", data={"vara": "<b>Blöjor</b>"})
    assert "<b>Blöjor" not in client.get("/inkop").text
    first = lager.shopping()[0]
    member.post(f"/inkop/{first['id']}/klar", data={"klar": 1})
    assert client.get("/inkop/klara").json()["klara"][str(first["id"])] is True
    assert lager.shopping()[0]["done_by"] == "Bo"
    meat = next(i for i in lager.shopping() if i["name"] == "nötfärs")
    member.post(f"/inkop/{meat['id']}/byt", data={"produkt": "2"})
    client.post("/veckoplan/godkann")
    wait(app)
    items = lager.shopping()
    assert next(i for i in items if i["name"] == "nötfärs")["products"][0]["id"] == "2"
    assert any(i["manual"] for i in items)
    member.post(f"/inkop/{items[-1]['id']}/ta-bort")


def test_unknown_ingredient_blocks_until_an_admin_approves(client, member, app, fake_ai, lager):
    prepare(client, allergens=["mjolk"], days="1")
    fake_ai.answers = [[dish("1-middag", "Korv", ingredient("falukorv"))]]
    plan(client, app)
    assert "falukorv" in client.get("/").text
    client.post("/veckoplan/godkann")
    assert lager.shopping() == []
    assert member.post("/godkann-vara", data={"vara": "falukorv"}).status_code == 403
    client.post("/godkann-vara", data={"vara": "falukorv"})
    client.post("/veckoplan/godkann")
    wait(app)
    assert lager.shopping()[0]["name"] == "falukorv"
    # Nya allergier nollar godkännandet.
    client.post("/installningar", data={**FORM, "allergens": ["mjolk", "agg"], "other_allergies": ""})
    assert "Kontrollera mot allergierna" in client.get("/").text


def test_new_allergy_stops_an_old_plan(client, app, lager):
    prepare(client)
    plan(client, app)
    client.post("/installningar", data={**FORM, "allergens": [], "other_allergies": "nötfärs"})
    assert "stämmer inte" in client.get("/").text
    client.post("/veckoplan/godkann")
    assert lager.shopping() == []


def test_barcode_warning_is_shown(client, app, off, lager):
    off["731"] = {"allergens_tags": [], "traces_tags": ["en:milk"]}
    prepare(client, allergens=["mjolk"])
    plan(client, app)
    client.post("/veckoplan/godkann")
    wait(app)
    text = client.get("/inkop").text
    assert "Kan innehålla mjölk" in text and "Läs etiketten" in text


def test_swap_with_ai_and_favorite(client, member, app, lager):
    prepare(client)
    plan(client, app)
    client.post("/veckoplan/godkann")
    wait(app)
    member.post("/ratt/1-middag/favorit")
    old = lager.favorites()[0]
    client.post("/ratt/1-middag/byt")
    assert wait(app) == ""
    new = lager.value("plan")
    assert new["ratter"][0]["titel"] != old["titel"] and new["godkand"] is False
    assert "Veckan har ändrats" in client.get("/inkop").text
    client.post("/ratt/1-middag/byt", data={"favorit": old["id"]})
    assert lager.value("plan")["ratter"][0]["titel"] == old["titel"]
    assert old["titel"] in member.get("/recept").text
    assert old["titel"] in member.get(f"/recept/{old['id']}").text


def test_quota_during_shopping_keeps_the_list(client, app, fake, lager):
    prepare(client)
    plan(client, app)
    fake.error = "daily_row_budget_exceeded"
    client.post("/veckoplan/godkann")
    assert "gratiskvot" in wait(app)
    assert "Inte uppslagen" in client.get("/inkop").text


def test_ai_settings(client, lager):
    text = client.post("/ai", data={"leverantor": "gemini", "modell": "", "tak": "100 000"}).text
    assert "Sparat" in text
    assert lager.value("ai")["budget"] == 100_000
    assert client.post("/ai", data={"leverantor": "x", "modell": "", "tak": "1"}).status_code == 422
    assert "saknas" in client.get("/mer").text


def test_unknown_page_is_explained(client):
    response = client.get("/finns-inte")
    assert response.status_code == 404 and "Sidan finns inte" in response.text


def test_order_page_links_to_the_shop(client, member, app, lager):
    prepare(client)
    plan(client, app)
    client.post("/veckoplan/godkann")
    wait(app)
    member.post("/inkop/lagg-till", data={"vara": "Blöjor"})
    text = member.get("/bestall").text
    assert 'href="https://www.willys.se/produkt/1_ST" target="_blank" rel="noopener noreferrer"' in text
    assert "Blöjor" in text and "salt" not in text
    item = lager.shopping()[0]["id"]
    response = member.post(f"/inkop/{item}/klar", data={"klar": 1, "fran": "bestall"}, follow_redirects=False)
    assert response.headers["location"] == "/bestall"


@pytest.mark.parametrize("link", ["javascript:alert(1)", "http://www.willys.se/x", "https://www.willys.se.ond.example/x",
                                  "https://www.willys.se@ond.example/x", None])
def test_only_links_to_the_shops_are_shown(link):
    assert inkop.shop_link({"urls": {"source": link}}) is None
