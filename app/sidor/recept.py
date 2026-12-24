"""Favoritrecepten och familjens omdömen."""

from fastapi import Form, HTTPException, Request

from .. import installningar, planering
from ..sprak import _
from .gemensamt import go


def routes(app, t, page):
    lager = t.lager

    @app.post("/omdome")
    def rate_dish(request: Request, titel: str = Form(""), omdome: str = Form(""), fran: str = Form("")):
        known = [*(v["ratt"] for v in lager.verdicts()), *lager.favorites(), *(e["ratt"] for e in t.calendar.eaten())]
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
        return page(request, "recept.html", favorites=lager.favorites(),
                    disliked=[v for v in lager.verdicts() if not v["gott"]])

    @app.get("/recept/{favorite_id}")
    def show_favorite(request: Request, favorite_id: int):
        dish = next((f for f in lager.favorites() if f["id"] == favorite_id), None)
        if not dish:
            raise HTTPException(404)
        return page(request, "ratt.html", dish=dish, label=_("Favorit"), slot=None, favorite=True, others=[],
                    breaks=planering.rule_breaks(dish, t.family() or installningar.DEFAULTS))

    @app.post("/recept/{favorite_id}/ta-bort")
    def remove_favorite(favorite_id: int):
        for dish in lager.favorites():
            if dish["id"] == favorite_id:
                lager.remove_favorite(dish["titel"])
        return go("/recept")
