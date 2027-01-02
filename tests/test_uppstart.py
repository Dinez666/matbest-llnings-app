from app.konton import Konton
from app.sidor.gemensamt import SETUP
from tests.conftest import PASSWORD
from tests.test_app import FORM

ACCOUNT = {"namn": "Anna", "losenord": PASSWORD, "igen": PASSWORD}


def test_passwords_must_match(visitor, lager):
    response = visitor.post("/start", data={**ACCOUNT, "igen": "nagot-annat"})
    assert response.status_code == 422 and "inte likadana" in response.text
    assert not Konton(lager).any()


def test_guide_goes_through_every_step(visitor):
    page = visitor.post("/start", data=ACCOUNT)
    assert page.url.path == "/nycklar" and "Steg 1 av 6" in page.text and "<nav" not in page.text
    for number, (_, path, title) in enumerate(SETUP, 1):
        text = visitor.get(path).text
        assert f"Steg {number} av 6: {title}" in text
        if number < len(SETUP):
            assert f'href="{SETUP[number][1]}"' in text
    # Att spara familjen och butiken leder vidare till nästa steg.
    family = {**FORM, "other_allergies": "kiwi"}
    assert visitor.post("/installningar", data=family).url.path == "/butik"
    visitor.get("/butik?q=75320")
    assert visitor.post("/butik", data={"butik": "willys:1001"}).url.path == "/kopplingar"
    assert visitor.post("/uppstart", data={"gor": "klar"}).url.path == "/"
    assert "Steg" not in visitor.get("/nycklar").text
    assert visitor.post("/installningar", data=family).url.path == "/"


def test_guide_can_be_skipped_and_run_again(visitor, lager):
    visitor.post("/start", data=ACCOUNT)
    assert "Fortsätt guiden" in visitor.get("/").text
    visitor.post("/uppstart", data={"gor": "klar"})
    assert "Starta guiden" in visitor.get("/").text
    assert visitor.post("/uppstart", data={"gor": "starta"}).url.path == "/nycklar"


def test_members_never_see_the_guide(client, member):
    client.post("/uppstart", data={"gor": "starta"})
    assert "Steg" not in member.get("/losenord").text and "guiden" not in member.get("/").text
    assert member.post("/uppstart", data={"gor": "klar"}).status_code == 403
