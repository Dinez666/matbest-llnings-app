"""De numrerade matlådorna i frysen."""

from datetime import date

from fastapi import Form, HTTPException, Request

from ..matlador import MAX_NUMBER, MAX_PORTIONS, UpptagetNummer
from ..skafferi import today
from ..sprak import _
from .gemensamt import go

MAX_SUGGESTIONS = 40


def routes(app, t, page):
    boxes = t.boxes

    def get(box_id):
        box = boxes.get(box_id)
        if not box:
            raise HTTPException(404)
        return box

    def box_page(request, status_code=200, draft=None, **context):
        dishes = [e["ratt"]["titel"] for e in reversed(t.week.eaten())] + [f["titel"] for f in t.lager.favorites()]
        return page(request, "matlador.html", status_code, boxes=boxes.all(), today=today(),
                    draft={"nummer": boxes.free_number(), **(draft or {})},
                    dishes=list(dict.fromkeys(dishes))[:MAX_SUGGESTIONS], MAX_NUMBER=MAX_NUMBER, MAX_PORTIONS=MAX_PORTIONS,
                    notices=t.notices.ready, **context)

    @app.get("/matlador")
    def show_boxes(request: Request, ratt: str = "", portioner: int = 0):
        return box_page(request, draft={"ratt": ratt[:80], "portioner": portioner} if ratt else {})

    @app.post("/matlador")
    def save_box(request: Request, nummer: int = Form(ge=1, le=MAX_NUMBER), ratt: str = Form(""),
                 portioner: int = Form(ge=1, le=MAX_PORTIONS), infryst: date = Form(), lada: int = Form(0)):
        dish = " ".join(ratt.split())[:80]
        if not dish or infryst > today():
            raise HTTPException(422)
        if lada:
            get(lada)
        try:
            boxes.save(nummer, dish, portioner, infryst.isoformat(), lada or None)
        except UpptagetNummer:
            return box_page(request, 422, {} if lada else {"ratt": dish, "portioner": portioner, "infryst": infryst},
                            error=_("Nummer {number} finns redan i frysen. Välj ett annat.", number=nummer))
        return go("/matlador")

    @app.post("/matlador/{box_id}/portion")
    def eat_portion(box_id: int):
        boxes.take(get(box_id)["id"])
        return go("/matlador")

    @app.post("/matlador/{box_id}/uppaten")
    def empty_box(box_id: int):
        boxes.remove(get(box_id)["id"])
        return go("/matlador")

    @app.post("/matlador/{box_id}/slangd")
    def throw_box(box_id: int):
        box = get(box_id)
        t.lager.add_waste(today().isoformat(), box["ratt"], box["portioner"], "portioner", None)
        boxes.remove(box_id)
        return go("/matlador")
