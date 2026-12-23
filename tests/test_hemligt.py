"""Nycklar krypteras, lösenord hashas och det som redan är sparat flyttas över."""

import hashlib
import sqlite3
from contextlib import closing

import httpx

from app import hemligt, kopior, starta
from app.ai import Ai
from app.konton import SCRYPT, Konton
from app.lager import Lager
from tests.conftest import PASSWORD

SECRETS = {"nycklar": {"PRIMAT_API_KEY": "hemlig-primat"}, "mealie": {"url": "http://x", "token": "hemlig-mealie"},
           "kalendernyckel": "hemlig-lank"}


def old_database(path):
    """En databas från en version som sparade nycklarna i klartext."""
    Lager(path)
    with closing(sqlite3.connect(path)) as db, db:
        for key, text in (("nycklar", '{"PRIMAT_API_KEY": "hemlig-primat"}'), ("kalendernyckel", '"hemlig-lank"'),
                          ("mealie", '{"url": "http://x", "token": "hemlig-mealie"}'), ("butik", '{"namn": "Willys"}')):
            db.execute("INSERT OR REPLACE INTO data VALUES (?, ?, '2026-12-22T00:00:00+00:00')", (key, text))


def test_secrets_are_never_readable_in_the_file(lager):
    for key, value in SECRETS.items():
        lager.set(key, value)
        assert lager.value(key) == value
    assert b"hemlig-" not in lager.path.read_bytes()
    assert (lager.path.parent / hemligt.FILE).stat().st_mode & 0o777 == 0o600


def test_old_secrets_are_encrypted_without_being_lost(tmp_path):
    old_database(tmp_path / "matapp.db")
    assert b"hemlig-" in (tmp_path / "matapp.db").read_bytes()
    lager = Lager(tmp_path / "matapp.db")
    assert b"hemlig-" not in lager.path.read_bytes()
    assert {key: lager.value(key) for key in SECRETS} == SECRETS and lager.value("butik") == {"namn": "Willys"}


def test_backups_are_encrypted_too(tmp_path):
    old_database(tmp_path / "matapp.db")
    copies = tmp_path / "kopior"
    copies.mkdir()
    kopior.copy_database(tmp_path / "matapp.db", copies / "matapp-2026-12-01-1000.db")
    (copies / "matapp-2026-12-02-1000.db").write_bytes(b"skadad" * 1000)
    starta.protect_all(tmp_path)
    assert b"hemlig-" not in (copies / "matapp-2026-12-01-1000.db").read_bytes()
    (tmp_path / "matapp.db").write_bytes((copies / "matapp-2026-12-01-1000.db").read_bytes())
    assert Lager(tmp_path / "matapp.db").value("nycklar") == SECRETS["nycklar"]


def test_without_the_key_file_secrets_must_be_entered_again(lager):
    lager.set("nycklar", SECRETS["nycklar"])
    lager.set("butik", {"namn": "Willys"})
    (lager.path.parent / hemligt.FILE).unlink()
    assert lager.value("nycklar") is None and lager.value("butik")
    lager.set("nycklar", {"PRIMAT_API_KEY": "ny-nyckel"})
    assert lager.value("nycklar") == {"PRIMAT_API_KEY": "ny-nyckel"}


def test_old_password_hash_is_strengthened_at_login(lager):
    accounts = Konton(lager)
    accounts.create("Anna", PASSWORD, "admin")
    old = "00" * 16 + "$" + hashlib.scrypt(PASSWORD.encode(), salt=bytes(16), p=1, **SCRYPT).hex()

    def stored():
        return sqlite3.connect(lager.path).execute("SELECT losenord FROM anvandare").fetchone()[0]

    with lager.db() as db:
        db.execute("UPDATE anvandare SET losenord = ?", (old,))
    assert accounts.login("Anna", PASSWORD, "x") and stored().startswith("3$") and PASSWORD not in stored()
    assert accounts.login("Anna", PASSWORD, "x")


def test_ai_only_gets_its_own_key_and_never_in_the_question(lager):
    sent = []

    def answer(request):
        sent.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]})

    lager.set("nycklar", {"PRIMAT_API_KEY": "hemlig-primat", "ANTHROPIC_API_KEY": "hemlig-claude",
                          "OPENAI_API_KEY": "hemlig-openai"})
    lager.set("mealie", SECRETS["mealie"])
    lager.set("ai", {"provider": "openai"})
    Ai(lager, {}, httpx.MockTransport(answer)).ask("system", "Gärna soppa hemlig-primat hemlig-mealie hemlig-openai", {})
    request = sent[0]
    assert request.headers["authorization"] == "Bearer hemlig-openai" and b"hemlig-" not in request.content
    assert "hemlig-primat" not in str(request.headers) and "Gärna soppa" in request.content.decode()
