"""Favoritrecepten och familjens omdömen."""

from datetime import date, timedelta

from fastapi import Form, HTTPException, Request

from .. import installningar, planering
from ..installningar import MEALS
from ..kalender import plan_dates, plan_entries
from ..mealie import MealieFel
from ..skafferi import today
from ..sprak import _
from .gemensamt import PLANNER, begin, go

PLAN_AHEAD = 14  # Så många dagar framåt går det att lägga in ett recept från Mealie.


def routes(app, t, page):
    lager = t.lager

    @app.post("/omdome")
    def rate_dish(request: Request, titel: str = Form(""), omdome: str = Form(""), fran: str = Form("")):
        known = [*(v["ratt"] for v in lager.verdicts()), *lager.favorites(), *(e["ratt"] for e in t.week.eaten())]
        dish = next((d for d in known if d["titel"] == titel), None)
        if not dish or omdome not in ("gott", "inte", "angra"):
            raise HTTPException(422)
        if omdome == "angra":
            lager.remove_verdict(titel)
        else:
            lager.set_verdict(dish, omdome == "gott", request.state.user["namn"])
            if omdome == "gott":
                lager.add_favorite(dish)
            else:
                lager.remove_favorite(titel)
        return go("/recept" if fran == "recept" else "/")

    @app.get("/recept")
    def show_recipes(request: Request):
        rows = t.pantry.all()
        favorites = [{**dish, "lage": t.pantry.lacking(dish, rows)} for dish in lager.favorites()]
        favorites.sort(key=lambda dish: len(dish["lage"]["saknas"]))  # Det som går att laga nu står först.
        return page(request, "recept.html", favorites=favorites,
                    disliked=[v for v in lager.verdicts() if not v["gott"]], mealie=t.mealie.ready)

    # Recept från Mealie

    def places():
        """Måltiderna som går att fylla, och rätten som ligger där nu. Dagar som hör till en annan plan är inte med."""
        plan, settings = t.week.plan(), t.family() or installningar.DEFAULTS
        dates = plan_dates(plan) if plan and (plan["ratter"] or plan.get("dagar")) else set()
        others = {e["datum"] for e in t.calendar.entries() if not plan or e.get("plan") != plan["id"]} - dates
        placed = {(e["datum"], e["maltid"]): e["ratt"]["titel"] for e in plan_entries(plan)} if plan else {}
        found = []
        for day in (today() + timedelta(days=n) for n in range(PLAN_AHEAD)):
            if day.isoformat() not in others:
                found += [{"varde": f"{day}/{meal}", "text": f"{planering.day_label(day)}, {_(MEALS[meal]).lower()}",
                           "nu": placed.get((day.isoformat(), meal))} for meal in settings["meals"]]
        return found

    @app.get("/recept/mealie", dependencies=PLANNER)
    def search_mealie(request: Request, q: str = "", till: str = ""):
        found, error = [], None
        try:
            found = t.mealie.search(" ".join(q.split())[:80]) if t.mealie.ready else []
        except MealieFel as problem:
            error = str(problem)
        return page(request, "mealie.html", found=found, error=error, q=q, till=till, ready=t.mealie.ready)

    @app.get("/recept/mealie/{slug}", dependencies=PLANNER)
    def show_mealie(request: Request, slug: str, till: str = ""):
        settings, recipe, error = t.family() or installningar.DEFAULTS, None, None
        try:
            recipe = t.mealie.fetch(slug)
        except MealieFel as problem:
            error = str(problem)
        return page(request, "mealie-recept.html", recipe=recipe, error=error, slug=slug, till=till, places=places(),
                    family=settings["adults"] + settings["children"], ready=t.family() and t.ai.config()["ready"])

    @app.post("/recept/mealie/{slug}", dependencies=PLANNER)
    def plan_mealie(slug: str, till: str = Form("")):
        settings = t.family()
        if till not in {place["varde"] for place in places()} or not settings or not t.mealie.ready:
            raise HTTPException(422)
        day, meal = till.split("/")
        begin(t.job, _("Hämtar receptet från Mealie"), t.week.from_mealie, settings, slug, date.fromisoformat(day), meal)
        return go("/")

    @app.get("/recept/{favorite_id}/laga")
    def cook_favorite(request: Request, favorite_id: int):
        dish = next((f for f in lager.favorites() if f["id"] == favorite_id), None)
        if not dish:
            raise HTTPException(404)
        return page(request, "laga.html", dish=dish, back=f"/recept/{favorite_id}", entry=None)

    @app.get("/recept/{favorite_id}")
    def show_favorite(request: Request, favorite_id: int):
        dish = next((f for f in lager.favorites() if f["id"] == favorite_id), None)
        if not dish:
            raise HTTPException(404)
        return page(request, "ratt.html", dish=dish, label=_("Favorit"), slot=None, favorite=True, others=[],
                    cook_path=f"/recept/{favorite_id}/laga", lacking=t.pantry.lacking(dish, t.pantry.all()),
                    breaks=planering.rule_breaks(dish, t.family() or installningar.DEFAULTS))

    @app.post("/recept/{favorite_id}/ta-bort")
    def remove_favorite(favorite_id: int):
        for dish in lager.favorites():
            if dish["id"] == favorite_id:
                lager.remove_favorite(dish["titel"])
        return go("/recept")
