"""Krypterar nycklar till andra tjänster. De går inte att hasha, eftersom appen måste kunna skicka dem vidare.

Krypteringsnyckeln ligger i en egen fil bredvid databasen och följer inte med i säkerhetskopiorna.
En kopia av databasen räcker därför inte för att läsa nycklarna.
"""

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

FILE = "hemlig.nyckel"
# Värden i tabellen data som krypteras.
SECRET = ("nycklar", "mealie", "kalendernyckel", "homeassistant", "homeassistant-notiser")
MARK = "krypterat:"


def _cipher(folder):
    path = Path(folder) / FILE
    try:
        # Bara ägaren får läsa filen, och en befintlig fil skrivs aldrig över.
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(handle, "wb") as file:
            file.write(Fernet.generate_key())
    return Fernet(path.read_bytes().strip())


def encrypt(folder, text):
    return MARK + _cipher(folder).encrypt(text.encode()).decode()


def decrypt(folder, text):
    """Texten, eller null om krypteringsnyckeln är en annan. Då får nycklarna fyllas i på nytt."""
    if not text.startswith(MARK):
        return text
    try:
        return _cipher(folder).decrypt(text.removeprefix(MARK).encode()).decode()
    except InvalidToken:
        return json.dumps(None)


def protect(database, folder):
    """Krypterar det som äldre versioner sparade i klartext, även det som ligger kvar på raderade sidor i filen."""
    with closing(sqlite3.connect(database, timeout=10)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'data'").fetchone():
            return False
        marks = ", ".join("?" * len(SECRET))
        plain = [(key, text) for key, text in
                 db.execute(f"SELECT nyckel, varde FROM data WHERE nyckel IN ({marks})", SECRET) if not text.startswith(MARK)]
        if not plain:
            return False
        with db:
            db.executemany("UPDATE data SET varde = ? WHERE nyckel = ?",
                           [(encrypt(folder, text), key) for key, text in plain])
        db.execute("VACUUM")
    return True
