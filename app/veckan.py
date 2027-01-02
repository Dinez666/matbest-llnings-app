"""Veckans plan, från förslag till inköpslista. Det som tar tid körs i bakgrunden, se jobb.py."""

import threading
import uuid
from collections import Counter
from datetime import date

from . import hamtade, inkop, installningar, planering
from .ai import AiFel
from .installningar import MEALS
from .kalender import plan_dates, plan_entries
from .mealie import MealieFel
from .prisdata import MAX_WAITS, Varusok, current
from .priskalla import PrisFel
from .recept import SITES
from .skafferi import identify, meal_key, rest_key, today
from .sprak import _

HISTORY = 40  # Så många rätter bakåt undviks när nya föreslås.


class Veckan:
    def __init__(self, t):
        self.t, self.lager = t, t.lager
        self._changing = threading.RLock()  # Annars försvinner en ändring när två i familjen byter rätt samtidigt.

    def plan(self):
        return self.lager.value("plan")

    def change(self, plan_id, change):
        """Ändrar rätterna om planen fortfarande är densamma, och kräver ett nytt godkännande."""
        with self._changing:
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
        with self._changing:
            if name in self.problems(plan, settings)[1]:
                self.lager.set("godkanda", {"for": planering.fingerprint(settings),
                                            "varor": sorted(self._approved(settings) | {name.lower()})})

    # Omdömen

    def disliked(self):
        return [v["titel"] for v in self.lager.verdicts() if not v["gott"]]

    def eaten(self):
        """Måltider vars tid har varit, eller som någon har markerat som lagade."""
        past = self.t.calendar.eaten()
        return [e for e in self.t.calendar.entries() if e in past or self.t.pantry.is_cooked(e)]

    def unrated(self):
        """Måltider som har varit och inte har fått något omdöme, med den senaste först."""
        rated, found = {v["titel"] for v in self.lager.verdicts()}, {}
        for entry in reversed(self.eaten()):
            if entry["ratt"]["titel"] not in rated:
                found.setdefault(entry["ratt"]["titel"], entry)
        return list(found.values())

    # Förslag

    def _suggest(self, settings, store, start, slots, rows, avoid, favorites, wish, sources):
        """Rätter från de valda källorna. Med både AI och sajter får de varannan måltid.

        Klarar AI:n inte alla måltider sparas de som blev klara, och felet visas.
        """
        t, offers, disliked = self.t, current(rows), self.disliked()
        settings = {**settings, **t.pantry.for_ai(start)}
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
            try:
                made = planering.suggest(t.ai, settings, rest, offers, avoid, favorites, wish, t.job.progress, disliked, prices)
            except AiFel as error:
                made = error.dishes
                if not made and not fetched:
                    raise
                t.job.error = _("Bara {done} av {total} måltider blev klara. {error}", done=len(fetched) + len(made),
                                total=len(slots), error=error)
            fetched |= {dish["plats"]: dish for dish in made}
        return [fetched[slot] for slot in slots if slot in fetched]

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
        dishes = self._suggest(settings, store, start, slots, rows, history, favorites, wish, sources)
        # En dag som blev utan förslag är inte med, så att mat som redan är godkänd den dagen ligger kvar.
        empty = {slot.split("-")[0] for slot in slots} - {dish["plats"].split("-")[0] for dish in dishes}
        days = [day for day in days if str(day) not in empty]
        self.lager.set("plan", {"id": uuid.uuid4().hex, "start": start.isoformat(), "dagar": days,
                                "kallor": sources, "onskemal": wish, "godkand": False, "ratter": dishes})
        self._remember(history, dishes)

    def replace(self, settings, store, plan, slots):
        rows = self.t.prices.offers(store["key"])[0]
        history = self.lager.value("historik", [])
        avoid = list(dict.fromkeys(history + [d["titel"] for d in plan["ratter"]]))
        settings = {**settings, "matlador": {d["plats"]: d.get("matlador", 0) for d in plan["ratter"]}}
        new = self._suggest(settings, store, date.fromisoformat(plan["start"]), slots, rows, avoid, [], plan["onskemal"],
                            plan.get("kallor", ["ai"]))
        chosen = {dish["plats"]: dish for dish in new}
        self.change(plan["id"], lambda dishes: [chosen.get(d["plats"], d) for d in dishes])
        self._remember(history, new)

    def from_mealie(self, settings, slug, when, meal):
        """Lägger in ett recept från Mealie på en dag. Måltiden som redan ligger där byts ut."""
        t = self.t
        family = settings["adults"] + settings["children"]
        recipe = t.mealie.fetch(slug)
        recipe["portioner"] = recipe["portioner"] or family
        old = next((e["ratt"] for e in plan_entries(self.plan() or {"start": when.isoformat(), "ratter": []})
                    if (e["datum"], e["maltid"]) == (when.isoformat(), meal)), {})
        slot, boxes = f"1-{meal}", old.get("matlador", 0)
        t.job.progress(_("Läser receptet"))
        dish = hamtade.one(t.ai, {**settings, "matlador": {slot: boxes}}, slot, recipe)
        self.place(dish, when, meal)

    def place(self, dish, when, meal):
        """Lägger in en rätt i planen som pågår, eller i en ny om den gamla har varit."""
        with self._changing:
            self._place(dish, when, meal)

    def _place(self, dish, when, meal):
        plan = self.plan()
        if not plan or max(plan_dates(plan)) < today().isoformat():
            plan = {"id": uuid.uuid4().hex, "start": when.isoformat(), "dagar": [], "kallor": ["ai"], "onskemal": "",
                    "ratter": []}
        dates = plan_dates(plan) if plan["ratter"] or plan["dagar"] else set()
        start = min(date.fromisoformat(plan["start"]), when)

        def number(day):
            return (date.fromisoformat(day) - start).days + 1

        placed = {(e["datum"], e["maltid"]): e["ratt"] for e in plan_entries(plan)} | {(when.isoformat(), meal): dish}
        dishes = [{**found, "plats": f"{number(day)}-{name}"} for (day, name), found in
                  sorted(placed.items(), key=lambda p: (p[0][0], list(MEALS).index(p[0][1])))]
        self.lager.set("plan", {**plan, "start": start.isoformat(), "ratter": dishes, "godkand": False,
                                "dagar": sorted(number(day) for day in dates | {when.isoformat()})})
        self._remember(self.lager.value("historik", []), [dish])

    # Det som alltid ska finnas hemma

    def restock(self):
        """Ser till att det som är under sin lägsta mängd står på inköpslistan, nu eller när arbetet som pågår är klart."""
        if not self.t.job.later(self._restock):
            self._restock()

    def _restock(self):
        t, lager = self.t, self.lager
        before = [i for i in lager.shopping() if not i["done"]]
        listed = {identify(i["name"])[0] for i in before if not i.get("home")}
        before = [i for i in before if not i["manual"]]
        items = [dict(item) for item in before]
        t.pantry.top_up(items)
        changed = [item for item, old in zip(items, before, strict=False) if item != old]
        added = [item for item in items[len(before):] if identify(item["name"])[0] not in listed]
        if not changed and not added:
            return
        # Listan gäller samma butik även om familjen har bytt sedan dess.
        store = lager.value("inkopsinfo", {}).get("nyckel") or (t.store() or {}).get("key")
        search = Varusok(lager, t.source(store), store) if store else None
        for item in changed + added:
            item["products"], item["searched"] = [], False
            if search and not item["home"]:
                inkop.find_products(item, t.family() or installningar.DEFAULTS, search, lager.value("varuval", {}).get(store, {}))
        if search:
            search.save()
        for item in changed:
            lager.update_shopping(item["id"], {key: item[key] for key in (
                "need", "missing", "always", "staple", "home", "pantry", "products", "searched")})
        lager.add_items(added)

    # Godkänd eller ångrad

    def shop(self, plan, settings, store):
        """Gör inköpslistan och skickar veckan vidare till kalendern och Mealie."""
        t, lager = self.t, self.lager
        same_week = lager.value("inkopsinfo", {}).get("plan") == plan["id"]
        search = Varusok(lager, t.source(store["key"]), store["key"], MAX_WAITS)
        choices = lager.value("varuval", {}).get(store["key"], {})
        cooked = [e for e in plan_entries(plan) if t.pantry.is_cooked(e)]
        items = inkop.combine(e["ratt"] for e in plan_entries(plan) if e not in cooked)  # Det lagade är redan köpt.
        t.pantry.mark(items, plan["id"])
        t.pantry.top_up(items)
        # Kan flera varor sökas i samma anrop tas basvarorna med, ifall de visar sig vara slut.
        search.prepare(inkop.shop_name(item["name"]) for item in items if not item["pantry"] or search.rules.together > 1)
        try:
            items = inkop.build_list(items, settings, search, choices, t.job.progress)
            if same_week:
                old, used = self._already_bought(plan, cooked)
                t.pantry.spare(inkop.keep_bought(items, old, lambda item: inkop.find_products(item, settings, search, choices),
                                                 used))
                for item, left in inkop.leftovers(old, items, used):
                    t.pantry.note_rest(item, left)
        finally:
            search.save()
        lager.replace_shopping(items, new_week=not same_week)
        lager.set("inkopsinfo", {"butik": store["name"], "kedja": store["chain"], "nyckel": store["key"],
                                 "plan": plan["id"]})
        with self._changing:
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

    def _already_bought(self, plan, cooked):
        """Raderna med det som är köpt till veckan, och det som lagade rätter har använt av det."""
        pantry, taken = self.t.pantry, Counter()
        for entry in cooked:
            taken.update(pantry.cooked().get(meal_key(entry), {}).get("behov", {}))
        old, used = [i for i in self.lager.shopping() if not i["manual"]], inkop.eaten([e["ratt"] for e in cooked], taken)
        rests = pantry.rests()
        for item in old:  # En äldre version sparade inte att någon hade svarat på frågan om det som blir över.
            if item["done"] and "got" not in item and rest_key(item) not in rests:
                item["apart"] = inkop.apart(item) - inkop.left_over(item)
        rests = {key: rest for key, rest in rests.items() if rest.get("plan") == plan["id"]}
        return [*old, *inkop.unclaimed(rests, old, used)], used

    def send(self, plan):
        self.t.calendar.publish(plan, self.t.mealie.send(plan, self.t.job.progress))

    def remove(self, plan):
        """Tar bort planen, och det som den lade in på inköpslistan, i kalendern och i Mealie."""
        t = self.t
        self.lager.set("plan", None)
        if self.lager.value("uttag", {}).get("plan") == plan["id"]:
            t.pantry.release(plan["id"])
            # Det färska ligger inte i skafferiet, så det glöms bort om ingen får frågan.
            old, used = self._already_bought(plan, [e for e in self.eaten() if e.get("plan") == plan["id"]])
            for item, left in inkop.leftovers(old, [], used):
                t.pantry.note_rest(item, left)
            self.lager.replace_shopping([])
            self.lager.set("inkopsinfo", {})
            self.restock()
        dates = t.calendar.withdraw(plan, [e for e in t.calendar.entries() if t.pantry.is_cooked(e)])
        if dates and t.mealie.ready:
            t.job.start(_("Tar bort veckan ur Mealie"), t.mealie.withdraw, dates)
