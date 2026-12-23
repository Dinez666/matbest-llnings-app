"""Hämtar priser i förväg, på det som är kvar av dagskvoten, så att de finns när nästa vecka ska planeras."""

import logging
import math
import time
from datetime import datetime, timedelta, timezone

from . import inkop
from .primat import PrimatError
from .prisdata import PRODUCTS_PER_TERM, REFRESH_AFTER, SWEDEN, Varusok

log = logging.getLogger("uvicorn.error")
START_HOUR = 22  # Kvoten nollställs vid midnatt UTC. På kvällen är resten av den över.
RESERVE = 300  # Rader som lämnas kvar till familjen.
ROWS_PER_TERM = 10
DAILY_ROWS = 2000
LEAST_ROOM = 400
OFFERS_GUESS = 800
PAUSE = 1.5  # Gratisnivån tillåter 60 anrop i minuten.
KEY = "forhand"
COMMON = """potatis, sötpotatis, morötter, gul lök, rödlök, vitlök, purjolök, broccoli, blomkål, vitkål, spenat, tomater,
körsbärstomater, gurka, paprika, zucchini, champinjoner, isbergssallad, avokado, citron, äpplen, bananer, ingefära,
nötfärs, blandfärs, fläskfilé, fläskkotletter, bacon, falukorv, prinskorv, kycklingfilé, kycklinglårfilé, köttbullar,
laxfilé, torskfilé, räkor, tonfisk, ägg, mjölk, smör, grädde, matlagningsgrädde, crème fraiche, gräddfil, yoghurt,
riven ost, fetaost, halloumi, parmesan, pasta, spaghetti, lasagneplattor, ris, nudlar, bulgur, couscous,
krossade tomater, tomatpuré, kokosmjölk, kikärtor, kidneybönor, svarta bönor, röda linser, majs, vetemjöl, ströbröd,
havregryn, tortillabröd, bröd, fryst spenat, gröna ärtor, tofu, vegofärs, pesto, soja""".replace("\n", " ").split(", ")


class Forhand:
    def __init__(self, lager, primat, prices, pause=PAUSE):
        self.lager, self.primat, self.prices, self.pause = lager, primat, prices, pause

    def due(self, meals, now=None):
        """Dags först på kvällen, en gång per dygn, och bara när det redan finns mat planerad."""
        now = (now or datetime.now(timezone.utc)).astimezone(SWEDEN)
        today = now.date().isoformat()
        return (now.hour >= START_HOUR and bool(self.primat.key) and bool(self.lager.value("butik"))
                and any(entry["datum"] >= today for entry in meals)
                and self.lager.value(KEY, {}).get("datum") != today)

    def _terms(self, search):
        return search.due([inkop.shop_name(term) for term in COMMON])

    def run(self, progress=lambda text: None):
        store_key, done, error = self.lager.value("butik")["key"], False, None
        room = 0
        try:
            left = room = self.primat.rows_left() - RESERVE
            search = Varusok(self.lager, self.primat, store_key)
            _, missing, old = self._terms(search)
            # Nya priser på kända varor är billigast, så de går först.
            if old and left > 0:
                progress("Uppdaterar priser")
                left -= search.refresh(old, left)
                search.save()
                done, error = not search.error, search.error
            # Erbjudandena hämtas bara om kampanjerna har bytts och de får plats.
            size = self._offers_size(store_key)
            if not error and size and left >= size:
                progress("Hämtar erbjudanden")
                _, _, error = self.prices.offers(store_key)
                left, done = self.primat.rows_left() - RESERVE, True
            for number, term in enumerate(missing, 1):
                if error or left < ROWS_PER_TERM:
                    break
                progress(f"Hämtar priser, {number} av {len(missing)}")
                left -= search.fetch(term)
                error = search.error
                done = done or not error
                search.save()
                time.sleep(self.pause)
            if (missing or old or size) and not done and not error:
                error = "För lite är kvar av dagens gratiskvot hos Primat. Försök igen i morgon."
        except PrimatError as problem:
            error = str(problem)
        self.lager.set(KEY, {"datum": datetime.now(SWEDEN).date().isoformat(), "utrymme": room})
        if error:
            raise PrimatError(error)

    def _offers_size(self, store_key):
        """Ungefär hur många rader erbjudandena kostar, eller 0 om de sparade duger."""
        if self.prices.offers_are_fresh(store_key):
            return 0
        return len(self.lager.value(f"erbjudanden:{store_key}") or []) or OFFERS_GUESS

    def status(self, meals):
        """Hur mycket av prislistan som är aktuell och hur många dagar det tar innan allt är det."""
        store, today = self.lager.value("butik"), datetime.now(SWEDEN).date()
        search = Varusok(self.lager, self.primat, store["key"])
        terms, missing, old = self._terms(search)
        last = self.lager.value(KEY, {})
        need = (len(missing) * ROWS_PER_TERM + len(old) * PRODUCTS_PER_TERM + self._offers_size(store["key"]))
        result = {"total": len(terms), "fresh": len(terms) - len(missing) - len(old), "complete": not need,
                  "waiting": not any(entry["datum"] >= today.isoformat() for entry in meals)}
        if need:
            # Räknar med samma utrymme per kväll som sist, men aldrig mindre än LEAST_ROOM.
            room = min(max(last.get("utrymme", DAILY_ROWS - RESERVE), LEAST_ROOM), DAILY_ROWS - RESERVE)
            first = 1 if last.get("datum") == today.isoformat() else 0
            result["days"] = first + math.ceil(need / room) - 1
        else:
            oldest = min(datetime.fromisoformat(search.saved[term]["tid"]) for term in terms)
            result["days"] = max(0, (oldest + REFRESH_AFTER - search.now).days + 1)
        return result

    def loop(self, stop, meals, busy, every=timedelta(minutes=10)):
        while not stop.wait(every.total_seconds()):
            try:
                if not busy() and self.due(meals()):
                    self.run()
            except PrimatError as error:
                log.warning("Priserna kunde inte hämtas i förväg: %s", error)
            except Exception:
                log.exception("Hämtningen av priser i förväg misslyckades")
