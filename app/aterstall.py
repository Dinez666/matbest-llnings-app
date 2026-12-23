"""Nytt lösenord när ingen administratör kan logga in: docker compose exec matapp python -m app.aterstall"""

import getpass
import os

from .konton import KontoFel, Konton
from .lager import Lager

if __name__ == "__main__":
    accounts = Konton(Lager(os.environ.get("DATABAS", "data/matapp.db")))
    user = accounts.find(input("Kontots namn: "))
    if not user:
        raise SystemExit("Kontot finns inte.")
    try:
        accounts.set_password(user["id"], getpass.getpass("Nytt lösenord: "))
    except KontoFel as error:
        raise SystemExit(str(error)) from None
    print("Klart. Logga in med det nya lösenordet.")
