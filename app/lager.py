"""Lagring i en SQLite-fil: konton, inköpslista och JSON-värden per nyckel."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import hemligt

# Numren på inköpslistan återanvänds aldrig. Annars bockar en mobil med en gammal lista av fel vara.
SHOPPING = """(id INTEGER PRIMARY KEY AUTOINCREMENT, vara TEXT NOT NULL, klar INTEGER NOT NULL DEFAULT 0, klar_av TEXT,
    egen INTEGER NOT NULL DEFAULT 0)"""
ACCOUNTS = """(id INTEGER PRIMARY KEY, namn TEXT NOT NULL UNIQUE COLLATE NOCASE, losenord TEXT NOT NULL,
    roll TEXT NOT NULL CHECK (roll IN ('admin', 'familjeadmin', 'medlem')))"""
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS data (nyckel TEXT PRIMARY KEY, varde TEXT NOT NULL, sparad TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS anvandare {ACCOUNTS};
CREATE TABLE IF NOT EXISTS sessioner (
    nyckel TEXT PRIMARY KEY, anvandare INTEGER NOT NULL REFERENCES anvandare (id) ON DELETE CASCADE,
    slutar TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inkop {SHOPPING};
CREATE TABLE IF NOT EXISTS favoriter (id INTEGER PRIMARY KEY, titel TEXT NOT NULL UNIQUE, ratt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS omdomen (
    titel TEXT PRIMARY KEY, gott INTEGER NOT NULL, ratt TEXT NOT NULL, av TEXT NOT NULL, sparad TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS skafferi (nyckel TEXT PRIMARY KEY, namn TEXT NOT NULL, mangd REAL, enhet TEXT);
CREATE TABLE IF NOT EXISTS kop (
    id TEXT PRIMARY KEY, datum TEXT NOT NULL, vara TEXT NOT NULL, pris REAL NOT NULL, butik TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS slangt (
    id INTEGER PRIMARY KEY AUTOINCREMENT, datum TEXT NOT NULL, vara TEXT NOT NULL, mangd REAL, enhet TEXT, pris REAL);
CREATE TABLE IF NOT EXISTS lador (
    id INTEGER PRIMARY KEY AUTOINCREMENT, nummer INTEGER NOT NULL UNIQUE, ratt TEXT NOT NULL, portioner INTEGER NOT NULL,
    infryst TEXT NOT NULL, pamind TEXT);
"""


SWEDISH = str.maketrans("åäö", "{|}")  # Tecknen efter z, i samma ordning som i alfabetet.


def swedish(text):
    """Text att jämföra och sortera efter. SQLite kan bara själv jämföra stora och små bokstäver i a till z."""
    return text and text.casefold().translate(SWEDISH)


def _number_list_again(db):
    """Byter ut en inköpslista från en äldre version, där numren kunde återanvändas."""
    if "AUTOINCREMENT" in db.execute("SELECT sql FROM sqlite_master WHERE name = 'inkop'").fetchone()[0]:
        return
    db.execute("BEGIN")
    db.execute(f"CREATE TABLE inkop_ny {SHOPPING}")
    db.execute("INSERT INTO inkop_ny SELECT id, vara, klar, klar_av, egen FROM inkop")
    db.execute("DROP TABLE inkop")
    db.execute("ALTER TABLE inkop_ny RENAME TO inkop")


def _allow_new_roles(db):
    """Byter ut kontotabellen från en äldre version, som bara tillät behörigheterna admin och medlem."""
    if "familjeadmin" in db.execute("SELECT sql FROM sqlite_master WHERE name = 'anvandare'").fetchone()[0]:
        return
    db.execute("PRAGMA foreign_keys = OFF")  # Annars tar DROP TABLE med sig sessionerna, och alla loggas ut.
    db.execute("BEGIN IMMEDIATE")
    db.execute(f"CREATE TABLE anvandare_ny {ACCOUNTS}")
    db.execute("INSERT INTO anvandare_ny SELECT id, namn, losenord, roll FROM anvandare")
    db.execute("DROP TABLE anvandare")
    db.execute("ALTER TABLE anvandare_ny RENAME TO anvandare")


# Kolumner som har kommit till efter hand. ungefar är 1 när appen själv har räknat ut datumet.
ADDED = {
    "skafferi": {"plats": "TEXT NOT NULL DEFAULT 'skafferi'", "bast_fore": "TEXT", "ungefar": "INTEGER NOT NULL DEFAULT 0",
                 "oppnad": "TEXT"},
    "kop": {"nyckel": "TEXT", "mangd": "REAL", "enhet": "TEXT"},
}


def _add_columns(db):
    """Lägger till det som saknas i en databas från en äldre version."""
    for table, columns in ADDED.items():
        known = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
        for name, kind in columns.items():
            if name not in known:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")


class Lager:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.execute("PRAGMA journal_mode = DELETE")  # WAL är osäkert i en mapp som delas med datorn.
            db.executescript(SCHEMA)
        with self.db() as db:  # En egen anslutning, för främmande nycklar går inte att stänga av mitt i en ändring.
            _allow_new_roles(db)
        with self.db() as db:
            _number_list_again(db)
            _add_columns(db)
        hemligt.protect(self.path, self.path.parent)

    @contextmanager
    def db(self):
        """En anslutning som sparar när blocket är klart och ångrar vid fel."""
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.create_function("svensk", 1, swedish, deterministic=True)
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, key):
        """Returnerar (värde, tidpunkt), eller (None, None) om nyckeln saknas."""
        with self.db() as db:
            row = db.execute("SELECT varde, sparad FROM data WHERE nyckel = ?", (key,)).fetchone()
        if row and key in hemligt.SECRET:
            row = {**dict(row), "varde": hemligt.decrypt(self.path.parent, row["varde"])}
        return (json.loads(row["varde"]), datetime.fromisoformat(row["sparad"])) if row else (None, None)

    def value(self, key, default=None):
        found, _ = self.get(key)
        return default if found is None else found

    def set(self, key, value):
        now, text = datetime.now(timezone.utc).isoformat(), json.dumps(value, ensure_ascii=False)
        if key in hemligt.SECRET:
            text = hemligt.encrypt(self.path.parent, text)
        with self.db() as db:
            db.execute(
                "INSERT INTO data VALUES (?, ?, ?) ON CONFLICT (nyckel) "
                "DO UPDATE SET varde = excluded.varde, sparad = excluded.sparad",
                (key, text, now),
            )

    # Inköpslistan

    def shopping(self):
        with self.db() as db:
            rows = db.execute("SELECT * FROM inkop ORDER BY id").fetchall()
        return [{**json.loads(r["vara"]), "id": r["id"], "done": bool(r["klar"]), "done_by": r["klar_av"],
                 "manual": bool(r["egen"])} for r in rows]

    def replace_shopping(self, items, new_week=False):
        """Byter ut veckans varor. Det familjen själv har skrivit upp ligger kvar, men i en ny vecka bara det som inte är köpt."""
        rows = [(json.dumps({key: value for key, value in item.items() if key not in ("done", "done_by")}, ensure_ascii=False),
                 int(item.get("done", False)), item.get("done_by")) for item in items]
        with self.db() as db:
            db.execute("DELETE FROM inkop WHERE egen = 0 OR (klar = 1 AND ?)", (new_week,))
            db.executemany("INSERT INTO inkop (vara, klar, klar_av) VALUES (?, ?, ?)", rows)

    def add_items(self, items):
        """Lägger till varor med uppgifter från butiken. De byts ut när nästa vecka godkänns."""
        with self.db() as db:
            db.executemany("INSERT INTO inkop (vara) VALUES (?)", [(json.dumps(i, ensure_ascii=False),) for i in items])

    def add_shopping(self, name):
        with self.db() as db:
            db.execute("INSERT INTO inkop (vara, egen) VALUES (?, 1)", (json.dumps({"name": name}, ensure_ascii=False),))

    def update_shopping(self, item_id, changes):
        with self.db() as db:
            row = db.execute("SELECT vara FROM inkop WHERE id = ?", (item_id,)).fetchone()
            if row:
                item = {**json.loads(row["vara"]), **changes}
                db.execute("UPDATE inkop SET vara = ? WHERE id = ?", (json.dumps(item, ensure_ascii=False), item_id))

    def check_shopping(self, item_id, done, name):
        """Om bocken ändrades. Två tryck i rad räknas som ett."""
        with self.db() as db:
            return db.execute("UPDATE inkop SET klar = ?, klar_av = ? WHERE id = ? AND klar != ?",
                              (int(done), name if done else None, item_id, int(done))).rowcount == 1

    def remove_shopping(self, item_id):
        with self.db() as db:
            db.execute("DELETE FROM inkop WHERE id = ? AND egen = 1", (item_id,))

    # Det som är köpt

    def purchases(self):
        """Alla köp med det senaste först."""
        with self.db() as db:
            return [dict(row) for row in db.execute("SELECT * FROM kop ORDER BY datum DESC, rowid DESC")]

    def add_purchase(self, when, name, price, store="", key=None, amount=None, unit=None):
        """key är varans nyckel i skafferiet. Med mängden går det att jämföra priset med nästa gång."""
        purchase_id = uuid.uuid4().hex
        with self.db() as db:
            db.execute("INSERT INTO kop (id, datum, vara, pris, butik, nyckel, mangd, enhet) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (purchase_id, when, name, price, store, key, amount or None, unit if amount else None))
        return purchase_id

    def remove_purchase(self, purchase_id):
        with self.db() as db:
            db.execute("DELETE FROM kop WHERE id = ?", (purchase_id,))

    def last_prices(self):
        """Det senaste köpet per vara och enhet, av dem där mängden är känd."""
        found = {}
        for row in self.purchases():
            if row["nyckel"] and row["mangd"]:
                found.setdefault((row["nyckel"], row["enhet"]), row)
        return found

    # Det som har slängts

    def waste(self):
        with self.db() as db:
            return [dict(row) for row in db.execute("SELECT * FROM slangt ORDER BY datum DESC, id DESC")]

    def add_waste(self, when, name, amount, unit, price):
        with self.db() as db:
            db.execute("INSERT INTO slangt (datum, vara, mangd, enhet, pris) VALUES (?, ?, ?, ?, ?)",
                       (when, name, amount, unit, price))

    def remove_waste(self, waste_id):
        with self.db() as db:
            db.execute("DELETE FROM slangt WHERE id = ?", (waste_id,))

    # Favoritrecept

    def favorites(self):
        with self.db() as db:
            rows = db.execute("SELECT * FROM favoriter ORDER BY svensk(titel)").fetchall()
        return [{**json.loads(r["ratt"]), "id": r["id"]} for r in rows]

    def add_favorite(self, dish):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO favoriter (titel, ratt) VALUES (?, ?)",
                       (dish["titel"], json.dumps(dish, ensure_ascii=False)))

    def remove_favorite(self, title):
        with self.db() as db:
            db.execute("DELETE FROM favoriter WHERE titel = ?", (title,))

    # Omdömen

    def verdicts(self):
        """Familjens omdömen med det senaste först."""
        with self.db() as db:
            rows = db.execute("SELECT * FROM omdomen ORDER BY sparad DESC").fetchall()
        return [{"titel": r["titel"], "gott": bool(r["gott"]), "av": r["av"], "ratt": json.loads(r["ratt"])}
                for r in rows]

    def set_verdict(self, dish, good, name):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO omdomen VALUES (?, ?, ?, ?, ?)",
                       (dish["titel"], int(good), json.dumps(dish, ensure_ascii=False), name,
                        datetime.now(timezone.utc).isoformat()))

    def remove_verdict(self, title):
        with self.db() as db:
            db.execute("DELETE FROM omdomen WHERE titel = ?", (title,))
