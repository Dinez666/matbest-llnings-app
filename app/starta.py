"""Startar appen i Docker: flyttar äldre data, säkerhetskopierar och lämnar ifrån sig root.

Datamappen ligger på datorn, så att databasen finns kvar när containern byts ut.
"""

import os
import pwd
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from . import hemligt, kopior
from .tid import SWEDEN

DATA = Path("/data")
OLD = Path("/gammal")  # Docker-volymen som användes innan databasen fick en egen mapp.
NAME = "matapp.db"


def move_old_data(data, old):
    """Kopierar databasen från den gamla volymen en gång. Originalet lämnas orört."""
    if (data / NAME).exists() or not (old / NAME).exists():
        return False
    work = data / "flytt"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    # Volymen är skrivskyddad här, och SQLite behöver kunna skriva för att få med de sista ändringarna.
    for name in (NAME, NAME + "-wal"):
        if (old / name).exists():
            shutil.copyfile(old / name, work / name)
    kopior.copy_database(work / NAME, data / NAME)
    shutil.rmtree(work)
    return True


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
    try:
        if move_old_data(DATA, OLD):
            print("Databasen är flyttad från Docker-volymen till datamappen.")
        kopior.back_up(DATA / NAME, datetime.now(SWEDEN))  # Alltså även före varje uppdatering.
    except kopior.KopiaFel as error:
        raise SystemExit(f"{error} Inget har ändrats.") from None
    protect_all(DATA)
    if os.getuid() == 0:
        drop_root(DATA)
    os.execvp("uvicorn", ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000"])


if __name__ == "__main__":
    main()
