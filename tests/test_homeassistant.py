"""Inköpslistan till Home Assistant."""

import httpx
import pytest

from app.homeassistant import HomeAssistant, HomeAssistantFel
from app.inkop import item_text

ADDRESS = "http://192.168.1.10:8123"
FORM = {"adress": ADDRESS + "/", "lista": "todo.inkopslista"}


def test_text_shows_what_to_buy():
    product = {"name": "Mellanmjölk", "brand": "Arla", "package": "1,5 l", "count": 2}
    assert item_text({"name": "mjölk", "products": [product]}) == "mjölk: 2 × Mellanmjölk, Arla, 1,5 l"
    assert item_text({"name": "salt", "need": 5, "unit": "g"}) == "salt, 5 g"
    assert item_text({"name": "Blöjor", "warning": []}) == "Blöjor"
    assert item_text({"name": "bröd", "products": [{**product, "brand": ""}], "warning": ["agg"]}).endswith("(Kan innehålla ägg)")


def test_the_list_is_sent_and_kept_in_step(client, member, home, lager):
    assert "Skicka till Home Assistant" not in client.get("/inkop").text
    page = client.post("/kopplingar/homeassistant", data=FORM).text
    code = lager.value("homeassistant")["webhook"]
    assert "Home Assistant svarar" in page and f"webhook_id: &#34;{code}&#34;" in page and "entity_id: todo.inkopslista" in page
    client.post("/inkop/lagg-till", data={"vara": "Blöjor"})
    client.post("/inkop/lagg-till", data={"vara": "Kaffe"})
    assert "kvar att köpa: 2" in member.post("/inkop/homeassistant").text
    assert home.sent[-1] == (f"/api/webhook/{code}", {"lagg_till": ["Blöjor", "Kaffe"], "ta_bort": []})
    client.post(f"/inkop/{lager.shopping()[0]['id']}/klar", data={"klar": 1})
    client.post("/inkop/homeassistant")
    assert home.sent[-1][1] == {"lagg_till": ["Kaffe"], "ta_bort": ["Blöjor"]}


def test_what_was_sent_is_remembered_when_sending_fails(client, home, lager):
    client.post("/kopplingar/homeassistant", data=FORM)
    client.post("/inkop/lagg-till", data={"vara": "Kaffe"})
    client.post("/inkop/homeassistant")
    client.post(f"/inkop/{lager.shopping()[0]['id']}/klar", data={"klar": 1})
    home.status = 500
    assert "fel 500" in client.post("/inkop/homeassistant").text
    home.status = 200
    client.post("/inkop/homeassistant")
    assert home.sent[-1][1]["ta_bort"] == ["Kaffe"]


def test_a_list_that_breaks_the_allergies_is_not_sent(client, home, lager):
    from tests.conftest import FORM as FAMILY
    client.post("/kopplingar/homeassistant", data=FORM)
    client.post("/installningar", data=FAMILY)
    lager.replace_shopping([{"name": "ägg", "need": 6, "unit": "st", "pantry": False, "allergens": ["agg"], "products": []}])
    assert "Skicka till Home Assistant" not in client.get("/inkop").text
    assert client.post("/inkop/homeassistant").status_code == 422 and not home.sent


def test_the_code_is_secret_and_survives_a_new_address(client, member, home, lager):
    client.post("/kopplingar/homeassistant", data=FORM)
    code = lager.value("homeassistant")["webhook"]
    with lager.db() as db:
        assert code not in db.execute("SELECT varde FROM data WHERE nyckel = 'homeassistant'").fetchone()[0]
    client.post("/kopplingar/homeassistant", data={**FORM, "adress": "https://hemma.example"})
    assert lager.value("homeassistant")["webhook"] == code
    assert member.post("/kopplingar/homeassistant", data=FORM).status_code == 403
    client.post("/kopplingar/homeassistant/koppla-fran")
    assert code not in client.get("/kopplingar").text and client.post("/inkop/homeassistant").status_code == 422


@pytest.mark.parametrize("changes", [{"adress": "192.168.1.10:8123"}, {"adress": "http://a:b@x"},
                                     {"adress": ADDRESS + "/lovelace"}, {"lista": "inkopslista"},
                                     {"lista": 'todo.a"\n- x'}, {"lista": "todo.%(webhook)s"}])
def test_bad_settings_are_not_saved(client, home, lager, changes):
    assert client.post("/kopplingar/homeassistant", data={**FORM, **changes}).status_code == 422
    assert lager.value("homeassistant") is None


def test_another_server_is_recognised(home, lager):
    link = HomeAssistant(lager, httpx.MockTransport(home))
    link.configure(ADDRESS, "todo.x")
    home.name = "Mealie"
    with pytest.raises(HomeAssistantFel, match="inte från Home Assistant"):
        link.check()
