"""Tillägget för Home Assistant: att filerna stämmer med appen och att en gammal databas kan flyttas dit."""

import json
import os
import re
import sqlite3
from pathlib import Path

import pytest

from app import hemligt, kopior, starta
from app.konton import Konton
from app.lager import Lager
from tests.conftest import PASSWORD

ROOT = Path(__file__).parent.parent
CONFIG = (ROOT / "homeassistant/config.yaml").read_text("utf-8")
KEYS = {"PRIMAT_API_KEY": "hemlig-primat"}


def setting(name):
    return re.search(rf'^{name}: "?(.*?)"?$', CONFIG, re.M)[1]


@pytest.fixture
def folders(tmp_path):
    """Den nya appens datamapp och importmappen."""
    data, source = tmp_path / "data", tmp_path / "import"
    data.mkdir()
    source.mkdir()
    return data, source


def old_app(folder, name=starta.NAME):
    lager = Lager(folder / name)
    Konton(lager).create("Anna", PASSWORD, "admin")
    lager.set("nycklar", KEYS)


def test_home_assistant_gets_the_app_that_github_builds():
    workflow = (ROOT / ".github/workflows/tester.yml").read_text("utf-8")
    assert f"IMAGE: {setting('image')}:latest\n" in workflow
    assert re.fullmatch(r"\d+\.\d+\.\d+", setting("version"))
    assert f"## {setting('version')}\n" in (ROOT / "homeassistant/CHANGELOG.md").read_text("utf-8")


def test_port_and_folders_are_the_ones_the_app_uses():
    assert "EXPOSE 8000\n" in (ROOT / "Dockerfile").read_text() and "  8000/tcp: 1356\n" in CONFIG
    assert setting("webui") == "http://[HOST]:[PORT:8000]/"
    assert f"    path: {starta.IMPORT}\n    read_only: true\n" in CONFIG


def test_everything_follows_along(folders):
    data, source = folders
    old_app(source)
    Lager(data / starta.NAME)  # Den nya appen har startat en gång, men ingen har skapat ett konto.
    assert starta.import_data(data, source)
    lager = Lager(data / starta.NAME)
    assert Konton(lager).login("Anna", PASSWORD, "x") and lager.value("nycklar") == KEYS
    assert (source / starta.NAME).exists() and not (data / "flytt").exists()


def test_changes_still_in_the_log_file_follow_along(folders):
    data, source = folders
    old_app(source)
    db = sqlite3.connect(source / starta.NAME)
    db.execute("PRAGMA journal_mode = WAL")
    db.execute("UPDATE anvandare SET namn = 'Berit'")
    db.commit()
    assert (source / (starta.NAME + "-wal")).stat().st_size
    assert starta.import_data(data, source)
    db.close()
    assert [user["namn"] for user in Konton(Lager(data / starta.NAME)).all()] == ["Berit"]


def test_existing_accounts_are_never_replaced(folders, capsys):
    data, source = folders
    old_app(source)
    Konton(Lager(data / starta.NAME)).create("Kalle", PASSWORD, "admin")
    assert not starta.import_data(data, source) and "Ta bort filerna" in capsys.readouterr().out
    assert [user["namn"] for user in Konton(Lager(data / starta.NAME)).all()] == ["Kalle"]


def test_latest_backup_works_without_the_key_file(folders, capsys):
    data, source = folders
    old_app(source, "matapp-2026-12-30-0300.db")
    (source / "matapp-2026-12-29-0300.db").write_bytes(b"gammal")
    (source / hemligt.FILE).unlink()
    assert starta.import_data(data, source) and "Fyll i nycklarna" in capsys.readouterr().out
    lager = Lager(data / starta.NAME)
    assert Konton(lager).any() and lager.value("nycklar") is None


@pytest.mark.parametrize("wrong", ["skadad", "fel fil"])
def test_a_bad_file_changes_nothing(folders, wrong):
    data, source = folders
    Lager(data / starta.NAME)
    before = (data / starta.NAME).read_bytes()
    if wrong == "skadad":
        (source / starta.NAME).write_bytes(b"inte en databas" * 100)
    else:
        sqlite3.connect(source / starta.NAME).execute("CREATE TABLE annat (x)")
    with pytest.raises(kopior.KopiaFel, match="importmappen"):
        starta.import_data(data, source)
    assert (data / starta.NAME).read_bytes() == before and not (data / "flytt").exists()


def test_nothing_happens_outside_home_assistant(tmp_path):
    assert not starta.import_data(tmp_path, tmp_path / "finns-inte")


def test_proxy_address_comes_from_home_assistant(tmp_path, monkeypatch):
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "192.168.1.5")
    starta.read_options(tmp_path)
    (tmp_path / "options.json").write_text("{}")
    starta.read_options(tmp_path)
    assert os.environ["FORWARDED_ALLOW_IPS"] == "192.168.1.5"
    (tmp_path / "options.json").write_text(json.dumps({"proxyadress": "172.30.33.0/24"}))
    starta.read_options(tmp_path)
    assert os.environ["FORWARDED_ALLOW_IPS"] == "172.30.33.0/24" and "  proxyadress: str?\n" in CONFIG
