"""Vad maten kostar per månad, räknat på det som har bockats av."""

from datetime import date

from fastapi import Form, HTTPException, Request

from ..skafferi import today
from .gemensamt import amount, go

MONTHS = 12


def routes(app, t, page):
    lager = t.lager

    @app.get("/kostnad")
    def show_costs(request: Request, manad: str = ""):
        totals, purchases = {}, lager.purchases()
        for row in purchases:
            totals[row["datum"][:7]] = totals.get(row["datum"][:7], 0) + row["pris"]
        current = today().isoformat()[:7]
        totals.setdefault(current, 0)
        months = sorted(totals.items(), reverse=True)[:MONTHS]
        chosen = manad if manad in totals else current
        return page(request, "kostnad.html", months=months, most=max(totals.values()) or 1, chosen=chosen,
                    total=totals[chosen], rows=[row for row in purchases if row["datum"].startswith(chosen)],
                    today=today())

    @app.post("/kostnad")
    def add_cost(vara: str = Form(""), pris: str = Form(""), datum: date = Form()):
        name, price = " ".join(vara.split())[:80], amount(pris)
        if not name or not price or datum > today():
            raise HTTPException(422)
        lager.add_purchase(datum.isoformat(), name, price)
        return go(f"/kostnad?manad={datum.isoformat()[:7]}")

    @app.post("/kostnad/{purchase_id}/ta-bort")
    def remove_cost(purchase_id: str, manad: str = Form("")):
        lager.remove_purchase(purchase_id)
        return go(f"/kostnad?manad={manad}" if manad.replace("-", "").isdigit() else "/kostnad")
