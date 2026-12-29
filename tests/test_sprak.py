"""Språken: att allt är översatt, att valet gäller och att danska butiker får danska ord."""

import ast
import re
from pathlib import Path

import pytest

from app import installningar, lander, nycklar, planering, primat, skafferi, sprak
from app.ai import PROVIDERS
from app.konton import NOT_FIRST, ROLES
from app.sidor import gemensamt
from tests.conftest import START, wait

APP = Path(sprak.__file__).parent
MONTHS = ("jan", "feb", "mars", "apr", "maj", "juni", "juli", "aug", "sep", "okt", "nov", "dec")


def used_texts():
    """Alla svenska texter som visas: de som står i koden och mallarna, och de som väljs ur listor."""
    found = {text for path in (APP / "templates").glob("*.html")
             for _quote, text in re.findall(r"""\b_\((["'])(.*?)\1""", path.read_text("utf-8"))}
    for path in APP.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_":
                found |= {part.value for part in (node.args[0], *ast.iter_child_nodes(node.args[0]))
                          if isinstance(part, ast.Constant) and isinstance(part.value, str)}
    menu = re.search(r"for href, label, name in \[(.*?)\] %", (APP / "templates/bas.html").read_text("utf-8"))[1]
    return found | {*re.findall(r'\("[^"]*", "([^"]*)"', menu), *gemensamt.SCRIPT_TEXTS, *installningar.EQUIPMENT.values(),
                    *installningar.ALLERGENS.values(), *installningar.MEALS.values(), *planering.DAYS, *planering.UNITS,
                    "kg", "l", *ROLES.values(), NOT_FIRST, *(p["name"] for p in PROVIDERS.values()), *primat.MESSAGES.values(),
                    *(f["about"] for f in nycklar.FIELDS.values()), *(title for _name, _path, title in gemensamt.SETUP),
                    *(land.name for land in lander.LANDER.values()), *skafferi.COMMON, *skafferi.PLACES.values(),
                    *MONTHS, "Övrigt",
                    "Antal vuxna", "Antal barn", "Antal dagar",
                    "Mån", "Tis", "Ons", "Tors", "Fre", "Lör", "Sön"}


@pytest.fixture(autouse=True)
def swedish_afterwards():
    yield
    sprak.use("sv")


@pytest.mark.parametrize("code", sprak.TEXTS)
def test_everything_is_translated(code):
    texts, used = sprak.TEXTS[code], used_texts()
    assert not used - set(texts) and not set(texts) - used
    fields = re.compile(r"\{\w*\}")
    assert not {key for key, text in texts.items() if not text or sorted(fields.findall(key)) != sorted(fields.findall(text))}


def test_the_family_chooses_the_language(client, member, lager):
    assert 'lang="sv"' in client.get("/mer").text
    client.post("/sprak", data={"sprak": "en"})
    text = client.get("/mer").text
    assert '<html lang="en">' in text and "Pantry" in text and "Skafferiet" not in text
    assert "Family member" in member.get("/mer").text and lager.value("sprak") == "en"
    assert member.post("/sprak", data={"sprak": "da"}).status_code == 403
    assert client.post("/sprak", data={"sprak": "xx"}).status_code == 422


def test_the_first_page_follows_the_browser(visitor, lager):
    assert "Velkommen!" in visitor.get("/start", headers={"accept-language": "da-DK,da;q=0.9,en;q=0.8"}).text
    assert "Welcome!" in visitor.get("/start?sprak=en").text
    assert "Welcome!" in visitor.get("/start", headers={"accept-language": "da"}).text
    assert sprak.preferred("de, no;q=0.5") == "nb" and sprak.preferred("") == "sv"


@pytest.mark.parametrize("code", sprak.LANGUAGES)
def test_every_page_works_in_every_language(client, app, code):
    from tests.test_mat import plan, prepare
    client.post("/sprak", data={"sprak": code})
    prepare(client)
    assert plan(client, app) == ""
    client.post("/veckoplan/godkann")
    wait(app)
    for path in ("/", "/ratt/1-middag", "/inkop", "/bestall", "/erbjudanden", "/recept", "/skafferi", "/skafferi/ny",
                 "/skafferi/skanna", "/listor", "/kostnad", "/recept/mealie", f"/maltid/{START}/middag/laga", "/mer", "/butik",
                 "/butik?land=dk", "/butik?q=uppsala", "/installningar", "/ai", "/nycklar",
                "/kopplingar", "/anvandare", "/losenord"):
        assert client.get(path).status_code == 200, path


def test_values_are_escaped_in_translated_text():
    from markupsafe import Markup
    assert sprak._("Vald butik: {name}", name=Markup("<b>%s</b>") % "<i>") == "Vald butik: <b>&lt;i&gt;</b>"
    mixed = sprak._("Det här på listan stämmer inte med allergierna: {names}. Byt rätterna under {week} och godkänn igen.",
                    names="<script>", week=Markup("<a>x</a>"))
    assert "<script>" not in mixed and "<a>x</a>" in mixed


def test_recipes_follow_the_app_when_the_allergy_check_can_read_them():
    sprak.use("en")
    assert "svarar på engelska." in planering.system("se") and "mangdtext skriver du däremot på svenska" in planering.system("se")
    sprak.use("fi")
    assert "svarar på svenska.\n" in planering.system("se") and "svarar på danska." in planering.system("dk")
    sprak.use("da")
    assert 'Skriv "pensl"' in planering.system("dk")
