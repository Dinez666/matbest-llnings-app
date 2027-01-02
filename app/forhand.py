"""Hämtar priser i förväg, på det som är kvar av dagskvoten, så att de finns när nästa vecka ska planeras."""

import logging
import math
import time
from datetime import datetime, timedelta, timezone

from . import inkop
from .lander import of
from .prisdata import PRODUCTS_PER_TERM, SWEDEN, Varusok
from .priskalla import PrisFel
from .sprak import _

log = logging.getLogger("uvicorn.error")
START_HOUR = 22  # Kvoterna nollställs vid midnatt UTC. På kvällen är resten av den över.
PAUSE = 1.5  # Primat tillåter 60 anrop i minuten.
KEY = "forhand"
COMMON = {"se": """potatis, sötpotatis, morötter, gul lök, rödlök, vitlök, purjolök, broccoli, blomkål, vitkål, spenat, tomater,
körsbärstomater, gurka, paprika, zucchini, champinjoner, isbergssallad, avokado, citron, äpplen, bananer, ingefära,
nötfärs, blandfärs, fläskfilé, fläskkotletter, bacon, falukorv, prinskorv, kycklingfilé, kycklinglårfilé, köttbullar,
laxfilé, torskfilé, räkor, tonfisk, ägg, mjölk, smör, grädde, matlagningsgrädde, crème fraiche, gräddfil, yoghurt,
riven ost, fetaost, halloumi, parmesan, pasta, spaghetti, lasagneplattor, ris, nudlar, bulgur, couscous,
krossade tomater, tomatpuré, kokosmjölk, kikärtor, kidneybönor, svarta bönor, röda linser, majs, vetemjöl, ströbröd,
havregryn, tortillabröd, bröd, fryst spenat, gröna ärtor, tofu, vegofärs, pesto, soja""", "dk": """kartofler, søde kartofler,
gulerødder, løg, rødløg, hvidløg, porrer, forårsløg, broccoli,
blomkål, hvidkål, spidskål, spinat, tomater, cherrytomater, agurk, peberfrugt, squash, champignon, icebergsalat, avocado,
citron, lime, æbler, bananer, ingefær, chili, persille, hakket oksekød, hakket grisekød, hakket kalv og flæsk, hakket kylling,
svinemørbrad, svinekoteletter, nakkekoteletter, flæskesteg, medister, frikadeller, bacon, bacon i tern, skinke, pølser,
kyllingebryst, kyllingebrystfilet, kyllingeinderfilet, kyllingelår, hel kylling, oksekød i tern, hamburgerryg, laksefilet,
torskefilet, rødspættefilet, fiskefrikadeller, rejer, tun, æg, letmælk, minimælk, smør, piskefløde, madlavningsfløde,
creme fraiche, skyr, yoghurt, revet ost, skiveost, flødeost, feta, mozzarella, parmesan, halloumi, pasta, spaghetti,
lasagneplader, ris, nudler, bulgur, couscous, hakkede tomater, tomatpuré, passata, kokosmælk, kikærter, kidneybønner,
sorte bønner, røde linser, majs, hvedemel, rasp, havregryn, tortillas, rugbrød, toastbrød, burgerboller, pitabrød,
frosne ærter, frossen spinat, wokgrøntsager, tofu, pesto, soja, ketchup, remoulade, bouillon, rapsolie, olivenolie, sukker,
karrypasta, pizzadej"""}
COMMON = {land: words.replace("\n", " ").split(", ") for land, words in COMMON.items()}


class Forhand:
    def __init__(self, lager, source, prices, pause=PAUSE):
        """source(store_key) är tjänsten som butikens priser kommer från."""
        self.lager, self.source, self.prices, self.pause = lager, source, prices, pause

    def due(self, meals, now=None):
        """Dags först på kvällen, en gång per dygn, och bara när det redan finns mat planerad."""
        now = (now or datetime.now(timezone.utc)).astimezone(SWEDEN)
        today, store = now.date().isoformat(), self.lager.value("butik")
        return (now.hour >= START_HOUR and bool(store) and bool(self.source(store["key"]).key)
                and any(entry["datum"] >= today for entry in meals)
                and self.lager.value(KEY, {}).get("datum") != today)

    def _terms(self, search):
        return search.due([inkop.shop_name(term) for term in COMMON[of(search.store_key)]])

    def run(self, progress=lambda text: None):
        store_key, done, error = self.lager.value("butik")["key"], False, None
        source, room = self.source(store_key), 0
        rules = source.rules
        try:
            left = room = source.rows_left() - rules.reserve
            search = Varusok(self.lager, source, store_key)
            _all, missing, old = self._terms(search)
            # Nya priser på kända varor är billigast, så de går först.
            if old and left > 0:
                progress(_("Uppdaterar priser"))
                left -= search.refresh(old, left)
                search.save()
                done, error = not search.error, search.error
            # Erbjudandena hämtas bara om kampanjerna har bytts och de får plats.
            size = self._offers_cost(store_key)
            if not error and size and left >= size:
                progress(_("Hämtar erbjudanden"))
                error = self.prices.offers(store_key)[2]
                left, done = source.rows_left() - rules.reserve, True
            for start in range(0, len(missing), rules.together):
                terms = missing[start:start + rules.together]
                if error or left < rules.cost(len(terms), 0, 0):
                    break
                progress(_("Hämtar priser, {number} av {total}", number=start + len(terms), total=len(missing)))
                left -= search.fetch(*terms)
                error = search.error
                done = done or not error
                search.save()
                time.sleep(self.pause)
            if (missing or old or size) and not done and not error:
                error = _("För lite är kvar av gratiskvoten hos {name}. Appen försöker igen i morgon kväll.", name=rules.name)
        except PrisFel as problem:
            error = str(problem)
        self.lager.set(KEY, {"datum": datetime.now(SWEDEN).date().isoformat(), "utrymme": room})
        if error:
            raise PrisFel(error)

    def _offers_cost(self, store_key):
        """Ungefär vad erbjudandena kostar att hämta, eller 0 om de sparade duger."""
        if self.prices.offers_are_fresh(store_key):
            return 0
        rules = self.source(store_key).rules
        return rules.cost(0, 0, len(self.lager.value(f"erbjudanden:{store_key}") or []) or rules.offers_guess)

    def status(self, meals):
        """Hur mycket av prislistan som är aktuell och hur många dagar det tar innan allt är det."""
        store, today = self.lager.value("butik"), datetime.now(SWEDEN).date()
        source = self.source(store["key"])
        search, rules = Varusok(self.lager, source, store["key"]), source.rules
        terms, missing, old = self._terms(search)
        last = self.lager.value(KEY, {})
        need = rules.cost(len(missing), len(old) * PRODUCTS_PER_TERM, 0) + self._offers_cost(store["key"])
        result = {"total": len(terms), "fresh": len(terms) - len(missing) - len(old), "complete": not need,
                  "waiting": not any(entry["datum"] >= today.isoformat() for entry in meals)}
        if need:
            # Räknar med samma utrymme per kväll som sist, men aldrig mindre än rules.least.
            most = rules.quota - rules.reserve
            room = min(max(last.get("utrymme", most), rules.least), most)
            first = 1 if last.get("datum") == today.isoformat() else 0
            result["days"] = first + math.ceil(need / room) - 1
        else:
            oldest = min(datetime.fromisoformat(search.saved[term]["tid"]) for term in terms)
            result["days"] = max(0, (oldest + rules.refresh_after - search.now).days + 1)
        return result

    def loop(self, stop, meals, busy, every=timedelta(minutes=10)):
        while not stop.wait(every.total_seconds()):
            try:
                if not busy() and self.due(meals()):
                    self.run()
            except PrisFel as error:
                log.warning("Priserna kunde inte hämtas i förväg: %s", error)
            except Exception:
                log.exception("Hämtningen av priser i förväg misslyckades")
