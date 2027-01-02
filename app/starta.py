"""Startar appen i Docker: flyttar äldre data, säkerhetskopierar och lämnar ifrån sig root.

Datamappen ligger på datorn, så att databasen finns kvar när containern byts ut.
"""

import json
import os
import pwd
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import hemligt, kopior
from .tid import SWEDEN

DATA = Path("/data")
OLD = Path("/gammal")  # Docker-volymen som användes innan databasen fick en egen mapp.
IMPORT = Path("/import")  # Mappen i Home Assistant där en databas från en annan installation läggs.
NAME = "matapp.db"


def move_old_data(data, old):
    """Kopierar databasen från den gamla volymen en gång. Originalet lämnas orört."""
    if (data / NAME).exists() or not (old / NAME).exists():
        return False
    work = _borrow(data, old / NAME)
    kopior.copy_database(work / NAME, data / NAME)
    shutil.rmtree(work)
    return True


def _borrow(data, database):
    """Mappen med en egen kopia. Källan är skrivskyddad, och SQLite måste kunna skriva för att få med de sista ändringarna."""
    work = data / "flytt"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    for ending in ("", "-wal"):
        source = database.with_name(database.name + ending)
        if source.exists():
            shutil.copyfile(source, work / (NAME + ending))
    return work


def _has_accounts(database):
    if not database.exists():
        return False
    with closing(sqlite3.connect(database)) as db:
        return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name = 'anvandare'").fetchone()
                    and db.execute("SELECT 1 FROM anvandare").fetchone())


def import_data(data, source):
    """Tar över databasen från en annan installation, men bara innan någon har skapat ett konto här."""
    found = source / NAME
    if not found.exists():
        copies = sorted(source.glob("matapp-*.db"))  # Säkerhetskopiorna har datumet i namnet.
        if not copies:
            return False
        found = copies[-1]
    if _has_accounts(data / NAME):
        print(f"{found.name} i importmappen används inte, för här finns redan konton. Ta bort filerna där, "
              "de kan innehålla nycklar.")
        return False
    work = _borrow(data, found)
    try:
        ready = work / "hel.db"
        try:
            kopior.copy_database(work / NAME, ready)
        except kopior.KopiaFel:
            raise kopior.KopiaFel(f"{found.name} i importmappen är skadad. Kopiera den igen, eller ta bort den.") from None
        if not _has_accounts(ready):
            raise kopior.KopiaFel(f"{found.name} i importmappen har inga konton. Är det rätt fil? Annars ta bort den.")
        if (source / hemligt.FILE).exists():
            shutil.copyfile(source / hemligt.FILE, work / hemligt.FILE)
            (work / hemligt.FILE).replace(data / hemligt.FILE)
        else:
            print(f"{hemligt.FILE} saknas i importmappen. Fyll i nycklarna på nytt i appen.")
        for ending in ("-wal", "-shm"):  # Hör till den tomma databasen som ersätts.
            (data / (NAME + ending)).unlink(missing_ok=True)
        ready.replace(data / NAME)  # Sist, så att ett avbrott bara gör att importen körs igen.
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return True


def read_options(data):
    """Det som är ifyllt på tilläggets sida i Home Assistant."""
    path = data / "options.json"
    proxy = json.loads(path.read_text("utf-8")).get("proxyadress") if path.exists() else None
    if proxy:
        os.environ["FORWARDED_ALLOW_IPS"] = proxy


def protect_all(data):
    """Krypterar nycklarna i databasen och i alla kopior. En skadad kopia får inte stoppa appen."""
    for database in (data / NAME, *(data / kopior.FOLDER).glob("matapp-*.db")):
        try:
            if database.exists():
                hemligt.protect(database, data)
        except sqlite3.DatabaseError as error:
            print(f"Nycklarna i {database.name} kunde inte krypteras: {error}", file=sys.stderr)


def drop_root(data):
    """Kör vidare som den som äger datamappen, eller som användaren app om det är root."""
    owner = data.stat()
    uid, gid = owner.st_uid, owner.st_gid
    if uid == 0:
        app = pwd.getpwnam("app")
        uid, gid = app.pw_uid, app.pw_gid
    try:
        copies = data / kopior.FOLDER
        for path in (data, data / NAME, data / hemligt.FILE, copies, *copies.glob("matapp-*.db")):
            if path.exists():
                os.chown(path, uid, gid)
    except PermissionError:
        print("Datamappens ägare gick inte att ändra. Fortsätter ändå.", file=sys.stderr)
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)
    os.environ["HOME"] = "/tmp"


def main():
    os.umask(0o077)  # Databasen innehåller nycklar, så bara ägaren får läsa den.
    read_options(DATA)
    try:
        if move_old_data(DATA, OLD):
            print("Databasen är flyttad från Docker-volymen till datamappen.")
        if import_data(DATA, IMPORT):
            print("Databasen är importerad. Ta bort filerna ur importmappen, de innehåller nycklar.")
        kopior.back_up(DATA / NAME, datetime.now(SWEDEN))  # Alltså även före varje uppdatering.
    except kopior.KopiaFel as error:
        raise SystemExit(f"{error} Inget har ändrats.") from None
    protect_all(DATA)
    if os.getuid() == 0:
        drop_root(DATA)
    os.execvp("uvicorn", ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000"])


if __name__ == "__main__":
    main()
