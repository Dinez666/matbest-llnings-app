"""Veckans plan, från förslag till inköpslista. Det som tar tid körs i bakgrunden, se jobb.py."""

import uuid

from . import hamtade, inkop, planering
from .mealie import MealieFel
from .prisdata import Varusok, current
from .priskalla import PrisFel
from .recept import SITES
from .sprak import _

HISTORY = 40  # Så många rätter bakåt undviks när nya föreslås.


class Veckan:
    def __init__(self, t):
        self.t, self.lager = t, t.lager

    def plan(self):
        return self.lager.value("plan")

    def change(self, plan_id, change):
        """Ändrar rätterna om planen fortfarande är densamma, och kräver ett nytt godkännande."""
        plan = self.plan()
        if plan and plan["id"] == plan_id:
            self.lager.set("plan", {**plan, "ratter": change(plan["ratter"]), "godkand": False})

    # Allergier

    def _approved(self, settings):
        saved = self.lager.value("godkanda", {})
        return set(saved.get("varor", [])) if saved.get("for") == planering.fingerprint(settings) else set()

    def problems(self, plan, settings):
        """Regelbrott och ingredienser att godkänna, enligt inställningarna som gäller nu."""
        approved = self._approved(settings)
        breaks = [p for dish in plan["ratter"] for p in planering.rule_breaks(dish, settings)]
        unknown = sorted({v for dish in plan["ratter"] for v in planering.needs_approval(dish, settings, approved)},
                         key=str.lower)
        return breaks, unknown

    def approve_ingredient(self, name, plan, settings):
        unknown = self.problems(plan, settings)[1]
        if name in unknown:
            self.lager.set("godkanda", {"for": planering.fingerprint(settings),
                                        "varor": sorted(self._approved(settings) | {name.lower()})})

    # Omdömen

    def disliked(self):
        return [v["titel"] for v in self.lager.verdicts() if not v["gott"]]

    def unrated(self):
        """Måltider som har varit och inte har fått något omdöme, med den senaste först."""
        rated, found = {v["titel"] for v in self.lager.verdicts()}, {}
        for entry in reversed(self.t.calendar.eaten()):
            if entry["ratt"]["titel"] not in rated:
                found.setdefault(entry["ratt"]["titel"], entry)
        return list(found.values())

    # Förslag

    def _suggest(self, settings, store, slots, rows, avoid, favorites, wish, sources):
        """Rätter från de valda källorna. Med både AI och sajter får de varannan måltid."""
        t, offers, disliked = self.t, current(rows), self.disliked()
        settings = {**settings, "hemma": [row["namn"] for row in t.pantry.all() if row["kvar"] != 0]}
        # Arla och Köket är svenska, och deras ingredienser går inte att söka efter i en dansk butik.
        chosen = [source for source in sources if source in SITES and settings["land"] == "se"]
        fetched = {}
        if chosen:
            wanted = slots[::2] if "ai" in sources else slots
            fetched = hamtade.suggest(t.ai, chosen, t.sites, settings, wanted, offers, avoid, wish, t.job.progress, disliked)
        rest = [slot for slot in slots if slot not in fetched]
        if rest:  # Även måltider där inget recept från sajterna klarade allergierna.
            avoid = [*avoid, *(dish["titel"] for dish in fetched.values())]
            prices = inkop.price_lines(Varusok(self.lager, t.source(store["key"]), store["key"]), settings, planering.PRICE_LIMIT)
            for dish in planering.suggest(t.ai, settings, rest, offers, avoid, favorites, wish, t.job.progress, disliked, prices):
                fetched[dish["plats"]] = dish
        return [fetched[slot] for slot in slots]

    def _remember(self, history, dishes):
        self.lager.set("historik", (history + [d["titel"] for d in dishes])[-HISTORY:])

    def make(self, settings, store, dates, wish, sources, boxed=(), boxes=0):
        """dates är dagarna som ska planeras. boxed är de av dem som ska ge matlådor till dagen efter."""
        rows, _saved, error = self.t.prices.offers(store["key"])
        if rows is None:
            raise PrisFel(error)
        history = self.lager.value("historik", [])
        favorites = [f["titel"] for f in self.lager.favorites()][:20]
        start = min(dates)
        days, boxed = ([(day - start).days + 1 for day in sorted(chosen)] for chosen in (dates, boxed))
        slots, matlador = planering.slots_for(settings, days, boxed, boxes)
        settings = {**settings, "matlador": matlador}
        dishes = self._suggest(settings, store, slots, rows, history, favorites, wish, sources)
        self.lager.set("plan", {"id": uuid.uuid4().hex, "start": start.isoformat(), "dagar": days,
                                "kallor": sources, "onskemal": wish, "godkand": False, "ratter": dishes})
        self._remember(history, dishes)

    def replace(self, settings, store, plan, slots):
        rows = self.t.prices.offers(store["key"])[0]
        history = self.lager.value("historik", [])
        avoid = list(dict.fromkeys(history + [d["titel"] for d in plan["ratter"]]))
        settings = {**settings, "matlador": {d["plats"]: d.get("matlador", 0) for d in plan["ratter"]}}
        new = self._suggest(settings, store, slots, rows, avoid, [], plan["onskemal"], plan.get("kallor", ["ai"]))
        chosen = {dish["plats"]: dish for dish in new}
        self.change(plan["id"], lambda dishes: [chosen.get(d["plats"], d) for d in dishes])
        self._remember(history, new)

    # Godkänd eller ångrad

    def shop(self, plan, settings, store):
        """Gör inköpslistan och skickar veckan vidare till kalendern och Mealie."""
        t, lager = self.t, self.lager
        search, choices = Varusok(lager, t.source(store["key"]), store["key"]), lager.value("varuval", {}).get(store["key"], {})
        items = inkop.combine(plan["ratter"])
        t.pantry.mark(items, plan["id"])
        # Kan flera varor sökas i samma anrop tas basvarorna med, ifall de visar sig vara slut.
        search.prepare(inkop.shop_name(item["name"]) for item in items if not item["pantry"] or search.rules.together > 1)
        try:
            items = inkop.build_list(items, settings, search, choices, t.job.progress)
            if lager.value("inkopsinfo", {}).get("plan") == plan["id"]:
                inkop.keep_bought(items, lager.shopping(),
                                  lambda item: inkop.find_products(item, settings, search, choices))
        finally:
            search.save()
        lager.replace_shopping(items)
        lager.set("inkopsinfo", {"butik": store["name"], "kedja": store["chain"], "nyckel": store["key"],
                                 "plan": plan["id"]})
        now = self.plan()
        if now and now["id"] == plan["id"] and now["ratter"] == plan["ratter"]:
            lager.set("plan", {**now, "godkand": True})
            t.calendar.publish(plan)
        if search.error:
            t.job.error = _("Listan är klar, men en del varor eller priser kunde inte hämtas. {error}", error=search.error)
        if t.mealie.ready:
            try:
                self.send(plan)
            except MealieFel as error:
                t.job.error = " ".join(filter(None, [t.job.error, _("Planen kom inte in i Mealie. {error}", error=error)]))
        t.labels.check(items, settings["allergens"], t.job.progress)

    def send(self, plan):
        self.t.calendar.publish(plan, self.t.mealie.send(plan, self.t.job.progress))

    def remove(self, plan):
        """Tar bort planen, och det som den lade in på inköpslistan, i kalendern och i Mealie."""
        t = self.t
        self.lager.set("plan", None)
        if self.lager.value("uttag", {}).get("plan") == plan["id"]:
            t.pantry.release(plan["id"])
            self.lager.replace_shopping([])
            self.lager.set("inkopsinfo", {})
        dates = t.calendar.withdraw(plan)
        if dates and t.mealie.ready:
            t.job.start(_("Tar bort veckan ur Mealie"), t.mealie.withdraw, dates)
