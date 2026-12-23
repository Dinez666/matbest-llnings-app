"""Säkerhetskopiorna: när de tas, vilka som sparas och vad som händer om det går fel."""

import sqlite3
import threading
from datetime import datetime, timedelta

import pytest

from app import kopior
from app.kopior import KEEP_DAYS, KEEP_LATEST, SWEDEN, KopiaFel
from app.lager import Lager

MORNING = datetime(2026, 12, 1, 3, 5, tzinfo=SWEDEN)


@pytest.fixture
def database(tmp_path):
    return Lager(tmp_path / "data" / "matapp.db").path


def names(database):
    return [p.name.removeprefix("matapp-").removesuffix(".db") for p in sorted((database.parent / "kopior").iterdir())]


def value(path):
    with sqlite3.connect(path) as db:
        return db.execute("SELECT varde FROM data WHERE nyckel = 'a'").fetchone()[0]


def test_one_copy_a_day_is_kept_for_two_weeks(database):
    for number in range(KEEP_DAYS + 5):
        Lager(database).set("a", number)
        kopior.back_up(database, MORNING + timedelta(days=number))
    copies = sorted((database.parent / "kopior").iterdir())
    assert len(copies) == KEEP_DAYS and value(copies[-1]) == str(KEEP_DAYS + 4) and value(copies[0]) == "5"
    assert copies[0].stat().st_mode & 0o777 == 0o600


def test_restarts_in_a_row_do_not_push_out_older_days(database):
    for number in range(5):
        kopior.back_up(database, MORNING + timedelta(days=number))
    crash = MORNING + timedelta(days=5, hours=7)
    for minute in range(30):
        kopior.back_up(database, crash + timedelta(minutes=minute))
    kept = names(database)
    assert kept[:5] == [f"2026-12-0{day}-0305" for day in range(1, 6)]
    assert kept[5:] == ["2026-12-06-1005", *(f"2026-12-06-10{minute}" for minute in (32, 33, 34))]
    assert len(kept[6:]) == KEEP_LATEST


def test_the_night_copy_is_taken_once(database):
    assert not kopior.due(database, MORNING.replace(hour=2))
    assert kopior.due(database, MORNING)
    kopior.back_up(database, MORNING)
    assert not kopior.due(database, MORNING.replace(hour=22)) and kopior.due(database, MORNING + timedelta(days=1))


def test_nothing_is_copied_before_there_is_a_database(tmp_path):
    kopior.back_up(tmp_path / "matapp.db", MORNING)
    assert not (tmp_path / "kopior").exists()


def test_a_damaged_database_does_not_replace_the_good_copies(database):
    kopior.back_up(database, MORNING)
    database.write_bytes(database.read_bytes()[:4096] + b"skadad" * 3000)
    with pytest.raises(KopiaFel, match="skadad"):
        kopior.back_up(database, MORNING + timedelta(days=1))
    assert "2026-12-01-0305" in names(database) and "2026-12-02-0305" not in names(database)


def test_the_loop_survives_a_failed_copy(database, monkeypatch, caplog):
    stop, tries = threading.Event(), []

    def fails_once(path, now):
        tries.append(path)
        if len(tries) == 1:
            raise OSError("disken är full")
        stop.set()

    monkeypatch.setattr(kopior, "EVERY", 0.001)
    monkeypatch.setattr(kopior, "due", lambda path, now: True)
    monkeypatch.setattr(kopior, "back_up", fails_once)
    kopior.loop(stop, database)
    assert tries == [database, database] and "disken är full" in caplog.text


def test_the_app_starts_and_stops_the_loop(app, monkeypatch):
    from fastapi.testclient import TestClient
    started = []
    monkeypatch.setattr(kopior, "loop", lambda stop, path: started.append((stop, path.name)))
    with TestClient(app):
        assert started[0][1] == "test.db" and not started[0][0].is_set()
    assert started[0][0].is_set()
