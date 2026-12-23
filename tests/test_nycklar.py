import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai import Ai
from app.main import create_app
from app.nycklar import NyckelFel, Nycklar
from app.primat import Primat


def test_app_goes_before_env(lager):
    keys = Nycklar(lager, {"PRIMAT_API_KEY": "fran-env-filen"})
    assert keys.get("PRIMAT_API_KEY") == "fran-env-filen"
    keys.save({"PRIMAT_API_KEY": " fran-appen "})
    keys.save({"PRIMAT_API_KEY": "", "OLLAMA_URL": "http://dator:11434/"})
    assert keys.get("PRIMAT_API_KEY") == "fran-appen" and keys.get("OLLAMA_URL") == "http://dator:11434"
    keys.save({}, remove=["PRIMAT_API_KEY"])
    assert keys.get("PRIMAT_API_KEY") == ""


@pytest.mark.parametrize("values", [{"OPENAI_API_KEY": "med mellanslag"}, {"OPENAI_API_KEY": "å" * 20},
                                    {"OLLAMA_URL": "dator"}])
def test_bad_values_save_nothing(lager, values):
    with pytest.raises(NyckelFel):
        Nycklar(lager, {}).save({"PRIMAT_API_KEY": "giltig-nyckel", **values})
    assert lager.value("nycklar") is None


def test_keys_work_without_restart_and_are_never_shown(lager, monkeypatch):
    for name in ("PRIMAT_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "OLLAMA_URL"):
        monkeypatch.delenv(name, raising=False)
    seen = []

    def answer(request):
        seen.append((request.url.path, request.headers["authorization"]))
        return httpx.Response(200, json={}) if "ratt" in request.headers["authorization"] else httpx.Response(
            401, json={"error": {"code": "invalid_api_key"}})

    keys = Nycklar(lager)
    client = TestClient(create_app(
        lager, Primat(lambda: keys.get("PRIMAT_API_KEY"), transport=httpx.MockTransport(answer)), Ai(lager)))
    client.post("/start", data={"namn": "Anna", "losenord": "hemligt-ord", "igen": "hemligt-ord"})
    assert "Fyll i nycklarna" in client.get("/").text
    text = client.post("/nycklar", data={"PRIMAT_API_KEY": "fel-nyckel"}).text
    assert "Sparat, men" in text and "fel-nyckel" not in text
    text = client.post("/nycklar", data={"PRIMAT_API_KEY": "ratt-nyckel", "OPENAI_API_KEY": "sk-openai-nyckel"}).text
    assert "Primat svarar" in text and "ratt-nyckel" not in text and "sk-openai-nyckel" not in text
    assert seen[-1] == ("/api/v3/me", "Bearer ratt-nyckel")
    assert "Nycklarna är ifyllda" in client.get("/").text
    assert Ai(lager).config()["provider"] == "openai"
    client.post("/nycklar", data={"ta_bort": "OPENAI_API_KEY"})
    assert Ai(lager).config()["ready"] is False
