"""Veckan: förslagen, rätterna och godkännandet."""

from datetime import date, datetime, timedelta

from fastapi import Form, HTTPException, Request

from .. import inkop, planering
from ..installningar import MEALS
from ..kalender import plan_dates, plan_entries, with_boxes
from ..planering import MAX_BOXES, MAX_DAYS
from ..recept import SITES
from ..sprak import _
from ..tid import SWEDEN
from .gemensamt import PLANNER, begin, go

WEEKS = 5  # Så många veckor visar kalendern, med den här veckan först.


def bookable(today):
    """Datumen i kalendern: hela veckor, från måndagen den här veckan."""
    monday = today - timedelta(days=today.weekday())
    return [monday + timedelta(days=n) for n in range(7 * WEEKS)]


def by_date(entries):
    days = {}
    for entry in entries:
        days.setdefault(entry["datum"], []).append(entry)
    return [(planering.day_label(date.fromisoformat(day)), found) for day, found in days.items()]


def routes(app, t, page):
    lager, job, week = t.lager, t.job, t.week

    def get_plan():
        plan = week.plan()
        if not plan:
            raise HTTPException(404)
        return plan

    def get_dish(slot):
        plan = get_plan()
        dish = next((d for d in plan["ratter"] if d["plats"] == slot), None)
        if not dish:
            raise HTTPException(404)
        return plan, dish

    def get_entry(day, meal):
        """En godkänd måltid."""
        entry = next((e for e in t.calendar.entries() if (e["datum"], e["maltid"]) == (day.isoformat(), meal)), None)
        if not entry:
            raise HTTPException(404)
        return entry

    def cook_path(entry):
        return f"/maltid/{entry['datum']}/{entry['maltid']}/laga"

    def costs(plan):
        """Ungefär vad rätterna kostar, om inköpslistan hör till planen."""
        same = plan and lager.value("inkopsinfo", {}).get("plan") == plan["id"]
        return inkop.dish_costs(plan["ratter"], lager.shopping()) if same else {}

    def lacking_today(plan, entries):
        """Vad som saknas till dagens måltider, per plats i planen."""
        if not plan or not plan["godkand"] or lager.value("inkopsinfo", {}).get("plan") != plan["id"]:
            return {}
        now, items = datetime.now(SWEDEN).date().isoformat(), lager.shopping()
        return {e["ratt"]["plats"]: inkop.dish_lacking(e["ratt"], items) for e in entries
                if e["datum"] == now and not e.get("lada") and not t.pantry.is_cooked(e)}

    @app.get("/")
    def show_week(request: Request):
        settings, plan = t.family(), week.plan()
        breaks, unknown = [], []
        today, saved = datetime.now(SWEDEN).date(), t.calendar.entries()
        if plan and settings:
            breaks, unknown = week.problems(plan, settings)
        dates, plan_id = (plan_dates(plan), plan["id"]) if plan else (set(), None)
        others = [e for e in saved if e["datum"] not in dates and (not plan or e.get("plan") != plan_id)]
        meals = with_boxes([*others, *(plan_entries(plan) if plan else [])])
        mine = [e for e in meals if plan and (e["datum"] in dates or e.get("plan") == plan_id)]
        planned = {e["datum"] for e in saved}
        free = [day for day in bookable(today) if day > today and day.isoformat() not in planned]
        return page(request, "vecka.html", settings=settings, store=t.store(), ai=t.ai.config(), plan=plan, days=by_date(mine),
                    others=by_date(e for e in meals if e not in mine and e["datum"] >= today.isoformat()),
                    breaks=breaks, unknown=unknown, prices_ready=t.prices_ready(), today=today, eaten=week.unrated(),
                    sources=lager.value("receptkallor", ["ai"]), SITES=SITES if t.country() == "se" else {},
                    dates=bookable(today), planned=planned,
                    picked=free[:settings["days"]] if settings else [], day_label=planering.day_label, MAX_DAYS=MAX_DAYS,
                    costs=costs(plan), is_cooked=t.pantry.is_cooked, soon=t.pantry.soon(),
                    lacking=lacking_today(plan, mine), old_boxes=t.boxes.old(),
                    boxes=lager.value("matlador", 0), box_meal=planering.box_meal(settings), MAX_BOXES=MAX_BOXES)

    @app.post("/veckoplan", dependencies=PLANNER)
    def create_plan(dag: list[date] = Form([]), lada: list[date] = Form([]), onskemal: str = Form(""),
                    kalla: list[str] = Form([]), matlador: int = Form(0, ge=0, le=MAX_BOXES)):
        settings, store = t.family(), t.store()
        if not settings or not store:
            return go("/")
        today, dates = datetime.now(SWEDEN).date(), set(dag)
        if not 1 <= len(dates) <= MAX_DAYS or min(dates) < today or max(dates) > bookable(today)[-1]:
            raise HTTPException(422)
        boxed = dates & set(lada) if matlador else set()
        sources = [source for source in ("ai", *SITES) if source in kalla] or ["ai"]
        begin(job, _("Hämtar erbjudanden"), week.make, settings, store, dates, " ".join(onskemal.split())[:300],
              sources, boxed, matlador)
        lager.set("receptkallor", sources)
        lager.set("matlador", matlador if boxed else 0)
        return go("/")

    @app.post("/veckoplan/valda", dependencies=PLANNER)
    def deselect_dishes(plats: list[str] = Form([]), gor: str = Form("")):
        """Byter ut eller tar bort de rätter som är förbockade."""
        plan = get_plan()
        slots = [d["plats"] for d in plan["ratter"] if d["plats"] in plats]
        if gor not in ("byt", "ta-bort"):
            raise HTTPException(422)
        if job.running:
            raise HTTPException(409)
        if not slots:
            return go("/")
        if gor == "byt":
            begin(job, _("Föreslår nya rätter"), week.replace, t.family(), t.store(), plan, slots)
        elif len(slots) == len(plan["ratter"]):
            week.remove(plan)
        else:
            week.change(plan["id"], lambda dishes: [d for d in dishes if d["plats"] not in slots])
        return go("/")

    @app.post("/veckoplan/godkann", dependencies=PLANNER)
    def approve_plan():
        plan, settings = get_plan(), t.family()
        breaks, unknown = week.problems(plan, settings)
        if breaks or unknown:
            return go("/")
        begin(job, _("Skapar inköpslistan"), week.shop, plan, settings, t.store())
        return go("/inkop")

    @app.post("/godkann-vara", dependencies=PLANNER)
    def approve_ingredient(vara: str = Form("")):
        week.approve_ingredient(vara, get_plan(), t.family())
        return go("/#godkann")

    # En rätt

    @app.get("/ratt/{slot}")
    def show_dish(request: Request, slot: str):
        plan, dish = get_dish(slot)
        settings, favorites = t.family(), lager.favorites()
        planned = {d["titel"] for d in plan["ratter"]}
        entry = next(e for e in plan_entries(plan) if e["ratt"] is dish)
        return page(request, "ratt.html", dish=dish, label=" · ".join(planering.slot_label(plan, slot)), slot=slot,
                    cost=costs(plan).get(slot), cook_path=cook_path(entry) if plan["godkand"] else None,
                    mealie=f"/recept/mealie?till={entry['datum']}/{entry['maltid']}" if t.mealie.ready else None,
                    MAX_BOXES=MAX_BOXES, favorite=dish["titel"] in {f["titel"] for f in favorites},
                    others=[f for f in favorites if f["titel"] not in planned and not planering.rule_breaks(f, settings)],
                    breaks=planering.rule_breaks(dish, settings))

    @app.get("/maltid/{day}/{meal}")
    def show_planned_dish(request: Request, day: date, meal: str):
        """En godkänd rätt från en annan plan än den som visas under Veckan."""
        entry, settings = get_entry(day, meal), t.family()
        return page(request, "ratt.html", dish=entry["ratt"], label=f"{planering.day_label(day)} · {_(MEALS[meal])}", slot=None,
                    cook_path=cook_path(entry),
                    breaks=planering.rule_breaks(entry["ratt"], settings) if settings else [])

    @app.get("/maltid/{day}/{meal}/laga")
    def cook_dish(request: Request, day: date, meal: str):
        entry = get_entry(day, meal)
        plan = week.plan()
        in_plan = plan and entry.get("plan") == plan["id"] and entry["ratt"] in plan["ratter"]
        return page(request, "laga.html", dish=entry["ratt"], entry=entry, cooked=t.pantry.is_cooked(entry),
                    back=f"/ratt/{entry['ratt']['plats']}" if in_plan else f"/maltid/{day}/{meal}")

    @app.post("/maltid/{day}/{meal}/lagat")
    def dish_is_cooked(day: date, meal: str, klar: int = Form(1)):
        entry = get_entry(day, meal)
        if job.running:  # Inköpslistan räknas just nu på det som finns hemma.
            raise HTTPException(409)
        if klar:
            t.pantry.cook(entry)
            return go("/")
        t.pantry.uncook(entry)
        return go(cook_path(entry))

    @app.post("/ratt/{slot}/byt", dependencies=PLANNER)
    def change_dish(slot: str, favorit: int = Form(0)):
        plan, dish = get_dish(slot)
        settings = t.family()
        if favorit:
            chosen = next((f for f in lager.favorites() if f["id"] == favorit), None)
            if not chosen or planering.rule_breaks(chosen, settings):
                raise HTTPException(422)
            if job.running:
                raise HTTPException(409)
            chosen = planering.with_portions({**chosen, "plats": slot}, planering.portions(settings, slot),
                                             dish.get("matlador", 0))
            week.change(plan["id"], lambda dishes: [chosen if d["plats"] == slot else d for d in dishes])
        else:
            begin(job, _("Föreslår en ny rätt"), week.replace, settings, t.store(), plan, [slot])
        return go("/")

    @app.post("/ratt/{slot}/matlador", dependencies=PLANNER)
    def change_boxes(slot: str, antal: int = Form(ge=0, le=MAX_BOXES)):
        plan, dish = get_dish(slot)
        if job.running:
            raise HTTPException(409)
        if antal != dish.get("matlador", 0):
            family_size = dish["portioner"] - dish.get("matlador", 0)
            week.change(plan["id"], lambda dishes: [planering.with_portions(d, family_size, antal)
                                                    if d["plats"] == slot else d for d in dishes])
        return go(f"/ratt/{slot}")

    @app.post("/ratt/{slot}/favorit")
    def favorite_dish(slot: str):
        dish = get_dish(slot)[1]
        if dish["titel"] in {f["titel"] for f in lager.favorites()}:
            lager.remove_favorite(dish["titel"])
        else:
            lager.add_favorite(dish)
        return go(f"/ratt/{slot}")
