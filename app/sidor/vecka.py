"""Veckan: förslagen, rätterna och godkännandet."""

from datetime import date, datetime, timedelta

from fastapi import Form, HTTPException, Request

from .. import planering
from ..planering import MAX_BOXES
from ..recept import SITES
from ..tid import SWEDEN
from .gemensamt import ADMIN, go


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

    @app.get("/")
    def show_week(request: Request):
        settings, plan = t.family(), week.plan()
        days, breaks, unknown = [], [], []
        if plan and settings:
            breaks, unknown = week.problems(plan, settings)
            for dish in plan["ratter"]:
                day, meal = planering.slot_label(plan, dish["plats"])
                if not days or days[-1][0] != day:
                    days.append((day, []))
                days[-1][1].append((meal, dish))
        today = datetime.now(SWEDEN).date()
        return page(request, "vecka.html", settings=settings, store=t.store(), ai=t.ai.config(), plan=plan, days=days,
                    breaks=breaks, unknown=unknown, primat_ready=bool(t.primat.key), today=today.isoformat(),
                    tomorrow=(today + timedelta(days=1)).isoformat(), eaten=week.unrated(),
                    sources=lager.value("receptkallor", ["ai"]), SITES=SITES,
                    boxes=lager.value("matlador", 0), box_meal=planering.box_meal(settings), MAX_BOXES=MAX_BOXES)

    @app.post("/veckoplan", dependencies=ADMIN)
    def create_plan(start: str = Form(""), onskemal: str = Form(""), kalla: list[str] = Form([]),
                    matlador: int = Form(0, ge=0, le=MAX_BOXES)):
        settings, store = t.family(), t.store()
        if not settings or not store:
            return go("/")
        try:
            first = date.fromisoformat(start)
        except ValueError:
            raise HTTPException(422) from None
        sources = [source for source in ("ai", *SITES) if source in kalla] or ["ai"]
        lager.set("receptkallor", sources)
        lager.set("matlador", matlador)
        job.start("Hämtar erbjudanden", week.make, settings, store, first, " ".join(onskemal.split())[:300],
                  sources, matlador)
        return go("/")

    @app.post("/veckoplan/valda", dependencies=ADMIN)
    def deselect_dishes(plats: list[str] = Form([]), gor: str = Form("")):
        """Byter ut eller tar bort de rätter som är förbockade."""
        plan = get_plan()
        slots = [d["plats"] for d in plan["ratter"] if d["plats"] in plats]
        if gor not in ("byt", "ta-bort") or job.running:
            raise HTTPException(422)
        if not slots:
            return go("/")
        if gor == "byt":
            job.start("Föreslår nya rätter", week.replace, t.family(), t.store(), plan, slots)
        elif len(slots) == len(plan["ratter"]):
            week.remove(plan)
        else:
            week.change(plan["id"], lambda dishes: [d for d in dishes if d["plats"] not in slots])
        return go("/")

    @app.post("/veckoplan/godkann", dependencies=ADMIN)
    def approve_plan():
        plan, settings = get_plan(), t.family()
        breaks, unknown = week.problems(plan, settings)
        if breaks or unknown:
            return go("/")
        job.start("Skapar inköpslistan", week.shop, plan, settings, t.store())
        return go("/inkop")

    @app.post("/godkann-vara", dependencies=ADMIN)
    def approve_ingredient(vara: str = Form("")):
        week.approve_ingredient(vara, get_plan(), t.family())
        return go("/#godkann")

    # En rätt

    @app.get("/ratt/{slot}")
    def show_dish(request: Request, slot: str):
        plan, dish = get_dish(slot)
        settings, favorites = t.family(), lager.favorites()
        planned = {d["titel"] for d in plan["ratter"]}
        return page(request, "ratt.html", dish=dish, label=" · ".join(planering.slot_label(plan, slot)), slot=slot,
                    MAX_BOXES=MAX_BOXES, favorite=dish["titel"] in {f["titel"] for f in favorites},
                    others=[f for f in favorites if f["titel"] not in planned and not planering.rule_breaks(f, settings)],
                    breaks=planering.rule_breaks(dish, settings))

    @app.post("/ratt/{slot}/byt", dependencies=ADMIN)
    def change_dish(slot: str, favorit: int = Form(0)):
        plan, dish = get_dish(slot)
        settings = t.family()
        if favorit:
            chosen = next((f for f in lager.favorites() if f["id"] == favorit), None)
            if not chosen or planering.rule_breaks(chosen, settings) or job.running:
                raise HTTPException(422)
            chosen = planering.with_portions({**chosen, "plats": slot}, planering.portions(settings, slot),
                                             dish.get("matlador", 0))
            week.change(plan["id"], lambda dishes: [chosen if d["plats"] == slot else d for d in dishes])
        else:
            job.start("Föreslår en ny rätt", week.replace, settings, t.store(), plan, [slot])
        return go("/")

    @app.post("/ratt/{slot}/matlador", dependencies=ADMIN)
    def change_boxes(slot: str, antal: int = Form(ge=0, le=MAX_BOXES)):
        plan, dish = get_dish(slot)
        if job.running:
            raise HTTPException(422)
        if antal != dish.get("matlador", 0):
            family_size = dish["portioner"] - dish.get("matlador", 0)
            week.change(plan["id"], lambda dishes: [planering.with_portions(d, family_size, antal)
                                                    if d["plats"] == slot else d for d in dishes])
        return go(f"/ratt/{slot}")

    @app.post("/ratt/{slot}/favorit")
    def favorite_dish(slot: str):
        _, dish = get_dish(slot)
        if dish["titel"] in {f["titel"] for f in lager.favorites()}:
            lager.remove_favorite(dish["titel"])
        else:
            lager.add_favorite(dish)
        return go(f"/ratt/{slot}")
