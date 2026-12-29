"""Matlådorna i frysen. Numret står på lådan, så det går att använda igen när lådan är uppäten."""

import logging
import sqlite3
from calendar import monthrange
from datetime import date, datetime

from .homeassistant import HomeAssistantFel
from .skafferi import today
from .sprak import _
from .tid import SWEDEN

log = logging.getLogger("uvicorn.error")
MONTHS = 3  # Så länge kan en låda ligga i frysen innan familjen får en påminnelse.
EVERY = 1800  # Sekunder mellan gångerna appen ser efter om någon låda ska påminnas om.
AWAKE = range(9, 21)  # Klockslagen då en notis får komma.
MAX_NUMBER, MAX_PORTIONS = 999, 50


class UpptagetNummer(Exception):
    """Numret står redan på en annan låda i frysen."""


def use_by(frozen):
    """Dagen då lådan har legat i frysen i MONTHS månader."""
    day = date.fromisoformat(frozen)
    year, month = day.year + (day.month - 1 + MONTHS) // 12, (day.month - 1 + MONTHS) % 12 + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


class Matlador:
    def __init__(self, lager):
        self.lager = lager

    def all(self):
        """Lådorna i nummerordning. gammal är sant när lådan har legat för länge."""
        with self.lager.db() as db:
            rows = [dict(row) for row in db.execute("SELECT * FROM lador ORDER BY nummer")]
        return [{**row, "gammal": use_by(row["infryst"]) <= today()} for row in rows]

    def old(self):
        """Lådorna som har legat för länge, med den äldsta först."""
        return sorted((box for box in self.all() if box["gammal"]), key=lambda box: box["infryst"])

    def get(self, box_id):
        return next((box for box in self.all() if box["id"] == box_id), None)

    def free_number(self):
        taken = {box["nummer"] for box in self.all()}
        return next(number for number in range(1, len(taken) + 2) if number not in taken)

    def save(self, number, dish, portions, frozen, box_id=None):
        """Lägger in en låda, eller ändrar den som har numret box_id. Ändras datumet påminner appen på nytt."""
        try:
            with self.lager.db() as db:
                if box_id is None:
                    db.execute("INSERT INTO lador (nummer, ratt, portioner, infryst) VALUES (?, ?, ?, ?)",
                               (number, dish, portions, frozen))
                else:
                    db.execute("UPDATE lador SET pamind = CASE WHEN infryst = ? THEN pamind END, "
                               "nummer = ?, ratt = ?, portioner = ?, infryst = ? WHERE id = ?",
                               (frozen, number, dish, portions, frozen, box_id))
        except sqlite3.IntegrityError:
            raise UpptagetNummer from None

    def take(self, box_id):
        """Någon har ätit en portion. Var det den sista är lådan tom."""
        with self.lager.db() as db:
            db.execute("UPDATE lador SET portioner = portioner - 1 WHERE id = ?", (box_id,))
            db.execute("DELETE FROM lador WHERE id = ? AND portioner <= 0", (box_id,))

    def remove(self, box_id):
        with self.lager.db() as db:
            db.execute("DELETE FROM lador WHERE id = ?", (box_id,))

    # Påminnelser

    def remind(self, notices, now):
        """Skickar en notis om lådorna som har blivit gamla sedan sist. Varje låda påminns om en gång."""
        if now.hour not in AWAKE or not notices.ready:
            return
        new = [box for box in self.old() if not box["pamind"]]
        if not new:
            return
        lines = [_("Matlåda {number}: {dish}", number=box["nummer"], dish=box["ratt"]) for box in new]
        notices.send(_("Mer än 3 månader i frysen"), "\n".join(lines))
        with self.lager.db() as db:
            db.executemany("UPDATE lador SET pamind = ? WHERE id = ?", [(now.date().isoformat(), box["id"]) for box in new])

    def loop(self, stop, notices):
        while not stop.wait(EVERY):
            try:
                self.remind(notices, datetime.now(SWEDEN))
            except (HomeAssistantFel, sqlite3.Error) as error:  # Den provar igen nästa gång.
                log.warning("Påminnelsen om matlådorna gick inte att skicka: %s", error)
