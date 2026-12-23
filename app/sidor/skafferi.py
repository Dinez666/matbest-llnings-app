"""Skafferiet: basvarorna som finns hemma."""

from fastapi import Form, HTTPException, Request

from ..planering import UNITS
from ..skafferi import COMMON, identify
from .gemensamt import amount, go


def routes(app, t, page):
    pantry = t.pantry

    @app.get("/skafferi")
    def show_pantry(request: Request):
        rows = pantry.all()
        known = {row["nyckel"] for row in rows}
        return page(request, "skafferi.html", rows=rows, UNITS=UNITS,
                    common=[n for n in COMMON if identify(n)[0] not in known])

    @app.post("/skafferi")
    def add_to_pantry(vara: list[str] = Form([])):
        for name in vara[:50]:
            name = " ".join(name.split())[:60]
            if name:
                pantry.set_home(name)
        return go("/skafferi")

    @app.post("/skafferi/mangd")
    def pantry_amount(nyckel: str = Form(""), mangd: str = Form(""), enhet: str = Form("")):
        row, measured = next((r for r in pantry.all() if r["nyckel"] == nyckel), None), amount(mangd)
        if not row or enhet not in UNITS:
            raise HTTPException(422)
        if measured is None:
            pantry.set_home(row["namn"])
        else:
            pantry.set_amount(row["namn"], measured, enhet)
        return go("/skafferi")

    @app.post("/skafferi/slut")
    def pantry_empty(nyckel: str = Form("")):
        pantry.remove(nyckel)
        return go("/skafferi")
