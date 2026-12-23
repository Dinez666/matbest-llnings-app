"""Säkerhetskopior av databasen: en varje gång appen startar och en varje natt.

De ligger i mappen kopior bredvid databasen. Krypteringsnyckeln följer inte med, se hemligt.py.
"""

import logging
import sqlite3
from contextlib import closing
from datetime import datetime

from .tid import SWEDEN

log = logging.getLogger("uvicorn.error")
FOLDER = "kopior"
NIGHT = 3  # Klockan tre, eller så snart appen kör efter det.
KEEP_LATEST = 3
KEEP_DAYS = 14  # Den första från varje dag, så att många omstarter i rad inte tränger ut de äldre.
EVERY = 600  # Sekunder mellan gångerna appen ser efter om det är dags.


class KopiaFel(Exception):
    """Databasen gick inte att kopiera."""


def copy_database(source, target):
    """En hel kopia, även om källan används eller inte stängdes rent. Målet dyker upp först när kopian är klar."""
    unfinished = target.with_name(target.name + ".delvis")
    unfinished.unlink(missing_ok=True)
    try:
        with closing(sqlite3.connect(source)) as old, closing(sqlite3.connect(unfinished)) as new:
            old.backup(new)
            new.execute("PRAGMA journal_mode = DELETE")
            whole = new.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    except sqlite3.OperationalError:  # Till exempel full disk. Det säger inget om databasen.
        raise
    except sqlite3.DatabaseError:
        whole = False
    if not whole:
        raise KopiaFel(f"Databasen {source} är skadad.")
    unfinished.chmod(0o600)
    unfinished.replace(target)


def _all(database):
    return sorted((database.parent / FOLDER).glob("matapp-*.db"))


def _day(copy):
    return copy.name.removeprefix("matapp-")[:10]


def back_up(database, now):
    if not database.exists():
        return
    (database.parent / FOLDER).mkdir(exist_ok=True)
    copy_database(database, database.parent / FOLDER / f"matapp-{now:%Y-%m-%d-%H%M}.db")
    copies = _all(database)
    first = {_day(copy): copy for copy in reversed(copies)}
    keep = {*copies[-KEEP_LATEST:], *(first[day] for day in sorted(first)[-KEEP_DAYS:])}
    for copy in copies:
        if copy not in keep:
            copy.unlink()


def due(database, now):
    return now.hour >= NIGHT and f"{now:%Y-%m-%d}" not in map(_day, _all(database))


def loop(stop, database):
    while not stop.wait(EVERY):
        now = datetime.now(SWEDEN)
        try:
            if due(database, now):
                back_up(database, now)
        except (KopiaFel, OSError, sqlite3.Error) as error:
            log.error("Nattens säkerhetskopia misslyckades: %s", error)
